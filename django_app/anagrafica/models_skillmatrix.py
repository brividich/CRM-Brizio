"""Skill Matrix MOD.187 — strato "abilitazione macchina I/L/U/O" (bridge).

Modulo *additivo* dentro l'app ``anagrafica``: aggiunge l'unico strato mancante
(abilitazione su ``assets.Asset`` con scala I/L/U/O, continuità operativa,
matrice persone×macchine) **riusando** qualifiche/formazione/dipendenti/reparti.

Convenzioni del progetto rispettate:
- dipendente agganciato via ``legacy_anagrafica_id`` (IntegerField), **nessuna FK**
  al modello dipendente;
- compatibilità SQL Server (mssql-django): nessun indice parziale, nessun
  ``UniqueConstraint`` con ``condition``, nessun campo ``unique`` nullable;
- read-only verso gli altri moduli (espone resolver, non accoppia all'indietro).

Importato in ``anagrafica/models.py`` con ``from .models_skillmatrix import *``
(come ``models_formazione``/``models_rischi``).
"""
from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


# ---------------------------------------------------------------------------
# Scala di abilitazione I/L/U/O (MT CN 06 §8.3) — ordinata I < L < U < O.
# Le etichette sono configurabili via SkillMatrixConfig; l'ordinale è fisso.
# Cella vuota = NON in lista (esclusione voluta), modellata come assenza di
# record con ``in_lista=True``, NON come un livello "0".
# ---------------------------------------------------------------------------
class LivelloSkm(models.TextChoices):
    IN_FORMAZIONE = "I", "In formazione"
    INTERMEDIO = "L", "Intermedio"
    AUTONOMO = "U", "Autonomo"
    ESPERTO = "O", "Formatore/Esperto"


# Ordinale per i confronti di soglia. I=1 < L=2 < U=3 < O=4.
ORDINE_LIVELLO: dict[str, int] = {
    LivelloSkm.IN_FORMAZIONE: 1,
    LivelloSkm.INTERMEDIO: 2,
    LivelloSkm.AUTONOMO: 3,
    LivelloSkm.ESPERTO: 4,
}


# Livello sulla singola competenza: 0-3 a video, stesso codice I/L/U/O nel database (briefing 21/12/2026).
# La corrispondenza è esatta, quindi «vale la competenza più bassa» dà direttamente il livello sulla mansione:
# una a 0 → I, una a 1 → L, una a 2 → U, tutte a 3 → O.
LIVELLI_COMPETENZA: dict[str, tuple[int, str]] = {
    LivelloSkm.IN_FORMAZIONE: (0, "Non la possiede"),
    LivelloSkm.INTERMEDIO: (1, "Base"),
    LivelloSkm.AUTONOMO: (2, "Autonomo"),
    LivelloSkm.ESPERTO: (3, "Esperto"),
}


def numero_competenza(livello: str | None) -> str:
    """Il livello di una competenza come si legge a video: «0»…«3», '' se non ancora valutata."""
    voce = LIVELLI_COMPETENZA.get(livello or "")
    return str(voce[0]) if voce else ""


def ordinale_livello(livello: str | None) -> int:
    """Ordinale del livello (0 se assente/non valido)."""
    return ORDINE_LIVELLO.get(livello or "", 0)


# ---------------------------------------------------------------------------
# Configurazione singleton
# ---------------------------------------------------------------------------
class SkillMatrixConfig(models.Model):
    """Parametri configurabili della skill matrix (singleton, pk=1)."""

    REGOLA_MIN = "MIN"
    REGOLA_MEDIA = "MEDIA"
    REGOLA_BLOCCANTI = "BLOCCANTI"
    # Decisione 15/10/2026 (Mansionario D16): le competenze si «sommano» (media),
    # ma una competenza bloccante insufficiente fa da tetto.
    REGOLA_MEDIA_TETTO = "MEDIA_TETTO"
    REGOLA_MULTIVOCE_CHOICES = [
        (REGOLA_MEDIA_TETTO, "Media delle voci, mai sopra la voce bloccante più bassa"),
        (REGOLA_MIN, "Vale la competenza più bassa: 0 = I, 1 = L, 2 = U, 3 = O"),
        (REGOLA_MEDIA, "Media delle voci"),
        (REGOLA_BLOCCANTI, "Minimo sulle sole voci bloccanti"),
    ]

    soglia_operativa = models.CharField(
        max_length=1, choices=LivelloSkm.choices, default=LivelloSkm.INTERMEDIO,
        help_text="Livello minimo (≥) per contare come operativo nel pool capacità.",
    )
    regola_multivoce = models.CharField(
        max_length=12, choices=REGOLA_MULTIVOCE_CHOICES, default=REGOLA_MIN,
        help_text="Come calcolare il livello della persona su una mansione con più competenze.",
    )
    finestra_continuita_mesi = models.PositiveSmallIntegerField(default=12)
    preavviso_continuita_mesi = models.PositiveSmallIntegerField(default=9)
    periodicita_refresh_mesi = models.PositiveSmallIntegerField(default=6)
    preavviso_refresh_giorni = models.PositiveSmallIntegerField(
        default=60,
        help_text="Giorni prima di prossima_revisione entro cui un reparto è "
                  "«in arrivo» nello scadenzario abilitazioni.",
    )
    sessione_ferma_giorni = models.PositiveSmallIntegerField(
        default=30, db_default=30,
        help_text="Sessione formativa aperta senza movimenti da questi giorni: promemoria a chi tocca. 0 = spento.",
    )
    soglia_uomo_solo = models.PositiveSmallIntegerField(
        default=2, help_text="Numero minimo di persone U/O per non essere a rischio "
                             "uomo-solo (MT CN 06 §8.2.2).",
    )
    # Segnali di sovraccarico: scelte aziendali, il portale non conosce le ore per mansione.
    soglia_concentrazione = models.PositiveSmallIntegerField(
        default=80, validators=[MinValueValidator(1), MaxValueValidator(100)],
        help_text="Da questa % di tempo media degli operativi la mansione è a carico concentrato.",
    )
    soglia_mansioni_persona = models.PositiveSmallIntegerField(
        default=8, validators=[MinValueValidator(1), MaxValueValidator(100)],
        help_text="Oltre questo numero di mansioni la persona è segnalata.",
    )
    includi_car_come_riserva = models.BooleanField(default=False)

    # Etichette configurabili della scala (default = MT CN 06 §8.3).
    etichetta_i = models.CharField(max_length=120, default="In formazione")
    etichetta_l = models.CharField(max_length=120, default="Intermedio")
    etichetta_u = models.CharField(max_length=120, default="Autonomo")
    etichetta_o = models.CharField(max_length=120, default="Formatore/Esperto")

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Configurazione Skill Matrix"
        verbose_name_plural = "Configurazione Skill Matrix"

    def __str__(self) -> str:
        return "Configurazione Skill Matrix"

    @classmethod
    def get_instance(cls) -> "SkillMatrixConfig":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @property
    def vale_la_piu_bassa(self) -> bool:
        """Regola del 21/12/2026: niente livello minimo né «bloccante» sulla singola competenza."""
        return self.regola_multivoce == self.REGOLA_MIN

    @property
    def soglia_operativa_ordinale(self) -> int:
        return ordinale_livello(self.soglia_operativa)

    def etichetta(self, livello: str) -> str:
        """Etichetta configurata per un livello (fallback alle choices)."""
        mappa = {
            LivelloSkm.IN_FORMAZIONE: self.etichetta_i,
            LivelloSkm.INTERMEDIO: self.etichetta_l,
            LivelloSkm.AUTONOMO: self.etichetta_u,
            LivelloSkm.ESPERTO: self.etichetta_o,
        }
        return mappa.get(livello) or dict(LivelloSkm.choices).get(livello, livello)


# ---------------------------------------------------------------------------
# Catalogo competenze MOD.187 (backbone import + cache match asset)
# ---------------------------------------------------------------------------
class CompetenzaSkm(models.Model):
    """Una competenza del foglio MOD.187 (macchina | processo | contatore).

    Backbone del catalogo: NON duplica qualifiche/asset, ma li **collega**.
    - tipo=macchina → ``asset`` (assets.Asset) risolto in F2a;
    - tipo=processo → ``tipo_qualifica`` (TipoQualifica) se corrispondente;
    - tipo=contatore → "corsi attivati" (gestito a parte come intero).
    """

    TIPO_MACCHINA = "macchina"
    TIPO_PROCESSO = "processo"
    TIPO_CONTATORE = "contatore"
    TIPO_CHOICES = [
        (TIPO_MACCHINA, "Macchina"),
        (TIPO_PROCESSO, "Processo"),
        (TIPO_CONTATORE, "Contatore"),
    ]

    CONF_ESATTO = "esatto"
    CONF_PARZIALE = "parziale"
    CONF_ASSENTE = "assente"
    CONF_NA = "na"
    CONFIDENZA_CHOICES = [
        (CONF_ESATTO, "Esatto"),
        (CONF_PARZIALE, "Parziale"),
        (CONF_ASSENTE, "Assente"),
        (CONF_NA, "Non applicabile"),
    ]

    competenza_key = models.CharField(max_length=120, unique=True)
    display = models.CharField(max_length=255, blank=True, default="")
    tipo = models.CharField(max_length=12, choices=TIPO_CHOICES, default=TIPO_MACCHINA, db_index=True)
    asset = models.ForeignKey(
        "assets.Asset", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="competenze_skm",
        help_text="Asset risolto (solo tipo=macchina).",
    )
    tipo_qualifica = models.ForeignKey(
        "anagrafica.TipoQualifica", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="competenze_skm",
        help_text="Qualifica collegata (solo tipo=processo, se corrispondente).",
    )
    # Corso qualificante (1.12): il livello ≥ L (INTERMEDIO) su questa macchina
    # richiede il corso completato e valido. Vuoto = nessun gate formativo.
    corso_qualificante = models.ForeignKey(
        "anagrafica.TrainingCourse", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="competenze_qualificate",
        help_text="Corso richiesto per superare il livello «In formazione» (I→L).",
    )
    alias_storici = models.TextField(blank=True, default="")
    note = models.TextField(blank=True, default="")

    # ── Mansionario (fase 2, spec 2026-10-15) ────────────────────────────
    # La colonna macchina/processo È la mansione lavorativa: sta sotto uno o
    # più ruoli, porta le sue mansioni di rischio (catalogo ``Mansione``) e,
    # se è un processo senza asset, dichiara il reparto (per le macchine il
    # reparto viene dall'asset).
    ruoli = models.ManyToManyField(
        "anagrafica.RuoloOperativo", blank=True, related_name="mansioni_skm",
        help_text="Ruoli sotto cui sta la mansione (di norma uno).",
    )
    mansioni_rischio = models.ManyToManyField(
        "anagrafica.Mansione", blank=True, related_name="mansioni_lavorative_skm",
        help_text="Mansioni di rischio che comporta chi la svolge.",
    )
    reparto = models.ForeignKey(
        "anagrafica.Reparto", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="mansioni_skm",
        help_text="Solo per i processi senza asset: per le macchine vale il reparto dell'asset.",
    )
    attiva = models.BooleanField(default=True, help_text="Mansione in uso nel Mansionario.")

    # ── Struttura della Qualità (MEGA SKILL MATRIX v8, 21/10/2026) ──────
    # Il «reparto» del file della Qualità è un'AREA del portale: la mansione sta
    # in un'area, il reparto è quello dell'area (vince sul testo dell'asset).
    area = models.ForeignKey(
        "anagrafica.AreaAziendale", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="mansioni_skm", help_text="Area della mansione; il reparto è quello dell'area.",
    )
    # Processo del Sistema di Gestione a cui la mansione contribuisce (Turtle, owner).
    processo_sgi = models.ForeignKey(
        "sistema_gestione.Processo", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="mansioni_lavorative", verbose_name="Processo SGI",
    )
    abilitazione_con_scadenza = models.BooleanField(
        default=False, verbose_name="Abilitazione con validità",
        help_text="Mansione soggetta a qualifica/abilitazione con validità o scadenza da gestire.",
    )
    # Divisione di una mansione in più mansioni (es. Marcatura → laser, manuale…):
    # la nuova parte «da valutare» e mostra il livello sulla vecchia come suggerimento.
    deriva_da = models.ForeignKey(
        "self", on_delete=models.SET_NULL, null=True, blank=True, related_name="derivate",
        help_text="Mansione da cui questa è nata per divisione: il livello lì è solo un suggerimento.",
    )
    # «Responsabilità del reparto»: una sola mansione per reparto, generata dal
    # ruolo responsabile del reparto; serve per appendere le competenze del responsabile.
    responsabilita_reparto = models.ForeignKey(
        "anagrafica.Reparto", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="mansioni_responsabilita",
    )
    # «Responsabilità dell'area»: una per area con un ruolo responsabile proprio
    # (le aree con il nome del reparto usano quella del reparto).
    responsabilita_area = models.ForeignKey(
        "anagrafica.AreaAziendale", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="mansioni_responsabilita",
    )
    # Mansioni di rischio proposte dal portale, in attesa di conferma HSE.
    mansioni_rischio_proposte = models.ManyToManyField(
        "anagrafica.Mansione", blank=True, related_name="proposte_mansioni_skm",
        help_text="Proposte del portale: valgono solo dopo la conferma HSE.",
    )

    # Esito del match asset (F2a). Mai usato come baseline finché non confermato.
    match_confidenza = models.CharField(
        max_length=10, choices=CONFIDENZA_CHOICES, default=CONF_NA, blank=True,
    )
    match_strategia = models.CharField(max_length=20, blank=True, default="")
    match_confermato = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["tipo", "competenza_key"]
        verbose_name = "Competenza Skill Matrix"
        verbose_name_plural = "Competenze Skill Matrix"
        constraints = [
            models.UniqueConstraint(
                fields=["responsabilita_reparto"], condition=models.Q(responsabilita_reparto__isnull=False),
                name="skm_responsabilita_reparto_unica",
            ),
            models.UniqueConstraint(
                fields=["responsabilita_area"], condition=models.Q(responsabilita_area__isnull=False),
                name="skm_responsabilita_area_unica",
            ),
        ]

    def __str__(self) -> str:
        return self.display or self.competenza_key

    @property
    def nome(self) -> str:
        return self.display or self.competenza_key

    def save(self, *args, **kwargs):
        # Il reparto segue l'area: una sola fonte, niente coppie incoerenti.
        if self.area_id:
            from .models import AreaAziendale

            reparto_id = AreaAziendale.objects.filter(pk=self.area_id).values_list("reparto_id", flat=True).first()
            if reparto_id and reparto_id != self.reparto_id:
                self.reparto_id = reparto_id
                if kwargs.get("update_fields") is not None:
                    kwargs["update_fields"] = list({*kwargs["update_fields"], "reparto"})
        super().save(*args, **kwargs)

    @property
    def reparto_effettivo(self) -> str:
        """Reparto della mansione: quello scelto (o dell'area) vince; per le macchine
        senza reparto scelto vale il testo del reparto dell'asset."""
        if self.reparto_id:
            return self.reparto.nome
        if self.asset_id and (getattr(self.asset, "reparto", "") or "").strip():
            return self.asset.reparto.strip()
        return ""

    @property
    def is_responsabilita(self) -> bool:
        return bool(self.responsabilita_reparto_id or self.responsabilita_area_id)


# ---------------------------------------------------------------------------
# Abilitazione macchina (lo strato nuovo)
# ---------------------------------------------------------------------------
CLASSIFICAZIONE_CHOICES = [
    ("D1T", "Diretto 1T"),
    ("D2T", "Diretto 2T"),
    ("I1T", "Indiretto 1T"),
    ("I2T", "Indiretto 2T"),
]


class AbilitazioneMacchina(models.Model):
    """Abilitazione I/L/U/O di un dipendente su una mansione (macchina o processo).

    Nata per le macchine (``asset``); dal Mansionario fase 2 si lega anche alla
    colonna della skill matrix (``competenza``), così vale pure per i processi
    senza asset. Per una macchina valgono entrambi i riferimenti.
    """

    STATO_ATTIVA = "attiva"
    STATO_SOSPESA = "sospesa"
    STATO_CHOICES = [
        (STATO_ATTIVA, "Attiva"),
        (STATO_SOSPESA, "Sospesa"),
    ]

    legacy_anagrafica_id = models.IntegerField(db_index=True)
    asset = models.ForeignKey(
        "assets.Asset", on_delete=models.PROTECT, related_name="abilitazioni_skm",
        null=True, blank=True,
        help_text="Vuoto per i processi senza asset.",
    )
    competenza = models.ForeignKey(
        CompetenzaSkm, on_delete=models.PROTECT, related_name="abilitazioni",
        null=True, blank=True,
        help_text="La mansione (colonna della skill matrix) a cui si riferisce l'abilitazione.",
    )
    livello = models.CharField(max_length=1, choices=LivelloSkm.choices)
    in_lista = models.BooleanField(
        default=True, help_text="Chi non è in lista non opera su quell'asset.",
    )
    stato = models.CharField(max_length=10, choices=STATO_CHOICES, default=STATO_ATTIVA)
    conteggiabile_nel_carico = models.BooleanField(
        default=True, help_text="False per i CAR: visibili ma fuori dal pool capacità.",
    )
    livello_richiesto = models.CharField(
        max_length=1, choices=LivelloSkm.choices, null=True, blank=True,
        help_text="Livello atteso per la mansione su quell'asset (marker ▲).",
    )
    car_legacy_id = models.IntegerField(null=True, blank=True, db_index=True)
    data_assegnazione = models.DateField(null=True, blank=True)
    prossima_revisione = models.DateField(null=True, blank=True)
    note = models.TextField(blank=True, default="")
    # Ottobre 2026: come la persona svolge la mansione (manodopera diretta o
    # indiretta, su un turno o su due) e quanto pesa sul suo tempo. I coefficienti
    # delle mansioni in lista e attive di una persona sommano 1
    # (``services.mansioni_coefficienti``).
    classificazione = models.CharField(max_length=3, choices=CLASSIFICAZIONE_CHOICES, blank=True, default="")
    coefficiente = models.DecimalField(max_digits=5, decimal_places=4, null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["asset__name", "legacy_anagrafica_id"]
        verbose_name = "Abilitazione macchina"
        verbose_name_plural = "Abilitazioni macchina"
        # Indici unique filtrati con condizione POSITIVA (IS NOT NULL): SQL Server
        # tratta i NULL come uguali in un unique normale, e non accetta NOT nel filtro.
        constraints = [
            models.UniqueConstraint(
                fields=["legacy_anagrafica_id", "asset"],
                condition=models.Q(asset__isnull=False),
                name="skm_uniq_abilitazione_persona_asset",
            ),
            models.UniqueConstraint(
                fields=["legacy_anagrafica_id", "competenza"],
                condition=models.Q(competenza__isnull=False),
                name="skm_uniq_abilitazione_persona_mansione",
            ),
        ]

    def __str__(self) -> str:
        return f"[{self.legacy_anagrafica_id}] {self.asset_id or self.competenza_id} = {self.livello}"

    def save(self, *args, **kwargs):
        # Un'abilitazione su macchina si aggancia da sola alla sua colonna: import,
        # refresh e aggiunte manuali esistenti lavorano per asset e restano validi.
        if self.asset_id and not self.competenza_id:
            self.competenza_id = (
                CompetenzaSkm.objects.filter(asset_id=self.asset_id, tipo=CompetenzaSkm.TIPO_MACCHINA)
                .order_by("pk").values_list("pk", flat=True).first()
            )
            if self.competenza_id and kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = list(kwargs["update_fields"]) + ["competenza"]
        super().save(*args, **kwargs)

    @property
    def ordinale(self) -> int:
        return ordinale_livello(self.livello)

    def is_operativa(self, soglia_ordinale: int) -> bool:
        """Operativa rispetto a una soglia già risolta (per il resolver, no query)."""
        return (
            self.stato == self.STATO_ATTIVA
            and self.in_lista
            and self.conteggiabile_nel_carico
            and self.ordinale >= soglia_ordinale
        )

    @property
    def is_operational(self) -> bool:
        """Operativa secondo la soglia corrente di SkillMatrixConfig."""
        return self.is_operativa(SkillMatrixConfig.get_instance().soglia_operativa_ordinale)

    @property
    def sotto_livello_richiesto(self) -> bool:
        """True se sotto il livello atteso per la mansione (marker ▲)."""
        if not self.livello_richiesto:
            return False
        return self.ordinale < ordinale_livello(self.livello_richiesto)


ORARIO_CHOICES = [("N", "N · normale"), ("T1", "T1 · primo turno"), ("T2", "T2 · secondo turno")]


class ProfiloMansioniPersona(models.Model):
    """Dati della persona sull'insieme delle sue mansioni (ottobre 2026).

    La classificazione prevalente si propone sulle mansioni nuove; «da rivedere»
    si accende quando i coefficienti sono stati ripartiti in automatico (mansione
    aggiunta o tolta) e qualcuno deve controllarli.
    """

    legacy_anagrafica_id = models.IntegerField(unique=True)
    classificazione_prevalente = models.CharField(max_length=3, choices=CLASSIFICAZIONE_CHOICES, blank=True,
                                                  default="")
    coefficienti_da_rivedere = models.BooleanField(default=False)
    # Orario di lavoro della persona come nel MOD.187 («Orario as is»): normale o turno.
    orario = models.CharField(max_length=3, choices=ORARIO_CHOICES, blank=True, default="")
    motivo = models.CharField(max_length=200, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")

    class Meta:
        verbose_name = "Profilo mansioni persona"
        verbose_name_plural = "Profili mansioni persona"

    def __str__(self) -> str:
        return f"[{self.legacy_anagrafica_id}] {self.classificazione_prevalente or '—'}"


# ---------------------------------------------------------------------------
# Catalogo unico delle competenze (Struttura Fase 5)
# ---------------------------------------------------------------------------
class CompetenzaCatalogo(models.Model):
    """Una competenza, una volta sola: la stessa voce usata da più mansioni.

    Ogni mansione tiene la sua voce (``VoceMacchinaCatalogo``) con livello minimo e
    requisiti propri; il catalogo le lega per nome, così una rinomina vale per tutte
    e il livello già valutato su una mansione si propone sulle altre.
    """

    nome = models.CharField(max_length=150)
    chiave = models.CharField(max_length=160, unique=True, help_text="Nome normalizzato (minuscole, spazi singoli).")
    descrizione = models.TextField(blank=True, default="")
    attiva = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "Competenza (catalogo)"
        verbose_name_plural = "Competenze (catalogo)"

    def __str__(self) -> str:
        return self.nome


# ---------------------------------------------------------------------------
# Macchine "più voci" (catalogo voci per tipo macchina) — popolamento CAR
# ---------------------------------------------------------------------------
def ore_testo(ore) -> str:
    """Ore senza zeri inutili e con la virgola: 16, 7,5."""
    from decimal import Decimal

    return f"{Decimal(str(ore)).normalize():f}".replace(".", ",")


class VoceMacchinaCatalogo(models.Model):
    """Competenza valutabile: una voce di una mansione (es. set-up, programmazione BM).

    Nata per *tipo* di macchina (``asset_type``); dal Mansionario fase 3 (D17) la
    voce appartiene a **una mansione** (``mansione``), con il suo livello minimo e
    gli eventuali requisiti formali (corso, qualifica, abilitazione MOD.128): senza
    il requisito la persona non supera «I – in formazione» su quella voce.
    """

    codice = models.CharField(max_length=60, unique=True)
    nome = models.CharField(max_length=150)
    descrizione = models.TextField(blank=True, default="")
    asset_type = models.CharField(
        max_length=20, blank=True, default="",
        help_text="Tipo macchina a cui si applica (vuoto = generica).",
    )
    mansione = models.ForeignKey(
        CompetenzaSkm, on_delete=models.CASCADE, null=True, blank=True, related_name="competenze",
        help_text="Mansione (colonna skill matrix) a cui appartiene la competenza.",
    )
    livello_minimo = models.CharField(
        max_length=1, choices=LivelloSkm.choices, default=LivelloSkm.AUTONOMO,
        help_text="Livello richiesto su questa competenza.",
    )
    bloccante = models.BooleanField(
        default=False, help_text="Sotto il minimo blocca l'abilitazione e fa da tetto al livello.",
    )
    corso = models.ForeignKey(
        "anagrafica.TrainingCourse", on_delete=models.SET_NULL, null=True, blank=True, related_name="competenze_mansione",
        help_text="Corso da avere completato e valido.",
    )
    qualifica = models.ForeignKey(
        "anagrafica.TipoQualifica", on_delete=models.SET_NULL, null=True, blank=True, related_name="competenze_mansione",
        help_text="Qualifica o patentino da avere valido.",
    )
    processo_mpq = models.ForeignKey(
        "anagrafica.ProcessoQualificato", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="competenze_mansione", help_text="Abilitazione MOD.128 da avere operativa.",
    )
    # Percorso formativo: come si acquisisce di solito la competenza. La sessione formativa lo propone,
    # il responsabile lo può cambiare riga per riga.
    PERCORSO_CHOICES = [("P", "Pregressa"), ("A", "Affiancamento"), ("C", "Corso")]
    modalita_prevista = models.CharField(
        max_length=1, choices=PERCORSO_CHOICES, blank=True, default="", db_default="",
        help_text="Modalità proposta nella sessione formativa.",
    )
    ore_previste = models.DecimalField(
        max_digits=6, decimal_places=1, null=True, blank=True, help_text="Ore di affiancamento o di corso previste.",
    )
    giorni_previsti = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="Giorni dall'apertura della sessione entro cui valutare la competenza.",
    )
    tutor_proposto = models.CharField(
        max_length=160, blank=True, default="", db_default="", help_text="Tutor proposto per l'affiancamento.",
    )
    ordine = models.PositiveSmallIntegerField(default=0)
    attiva = models.BooleanField(default=True)
    catalogo = models.ForeignKey(
        CompetenzaCatalogo, on_delete=models.SET_NULL, null=True, blank=True, related_name="voci",
        help_text="Competenza del catalogo unico (stessa competenza su più mansioni).",
    )

    class Meta:
        ordering = ["asset_type", "ordine", "codice"]
        verbose_name = "Voce macchina (catalogo)"
        verbose_name_plural = "Voci macchina (catalogo)"

    def __str__(self) -> str:
        return self.nome

    @property
    def percorso(self) -> str:
        """Il percorso in una riga: «Affiancamento · 16 ore · entro 30 giorni · tutor Rossi»; '' se non definito."""
        pezzi = [self.get_modalita_prevista_display()] if self.modalita_prevista else []
        if self.ore_previste:
            pezzi.append(f"{ore_testo(self.ore_previste)} ore")
        if self.giorni_previsti:
            pezzi.append(f"entro {self.giorni_previsti} giorni")
        if self.tutor_proposto:
            pezzi.append(f"tutor {self.tutor_proposto}")
        return " · ".join(pezzi)


class LivelloCompetenza(models.Model):
    """Il livello di una persona su una competenza: uno solo, valido per tutte le mansioni che la chiedono.

    Si scrive solo con ``services.competenze_catalogo.scrivi_livello``, che tiene lo storico. Il codice è
    I/L/U/O e a video si legge 0/1/2/3 (``numero_competenza``). Senza riga = non ancora valutata.
    """

    legacy_anagrafica_id = models.IntegerField(db_index=True)
    catalogo = models.ForeignKey(CompetenzaCatalogo, on_delete=models.CASCADE, related_name="livelli")
    livello = models.CharField(max_length=1, choices=LivelloSkm.choices)
    valutato_da = models.CharField(max_length=200, blank=True, default="")
    valutato_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Livello sulla competenza"
        verbose_name_plural = "Livelli sulle competenze"
        constraints = [
            models.UniqueConstraint(fields=["legacy_anagrafica_id", "catalogo"], name="skm_uniq_livello_competenza"),
        ]

    def __str__(self) -> str:
        return f"{self.legacy_anagrafica_id}/{self.catalogo_id} = {numero_competenza(self.livello)}"


class AbilitazioneMacchinaVoce(models.Model):
    """Livello per mansione usato fino al 22/12/2026. Non si legge né si scrive più: resta come copia
    di quello che c'era prima di ``LivelloCompetenza`` (migrazione 0334)."""

    abilitazione = models.ForeignKey(
        AbilitazioneMacchina, on_delete=models.CASCADE, related_name="voci",
    )
    voce = models.ForeignKey(VoceMacchinaCatalogo, on_delete=models.PROTECT, related_name="+")
    livello = models.CharField(max_length=1, choices=LivelloSkm.choices)

    class Meta:
        verbose_name = "Voce abilitazione macchina"
        verbose_name_plural = "Voci abilitazione macchina"
        constraints = [
            models.UniqueConstraint(
                fields=["abilitazione", "voce"], name="skm_uniq_abilitazione_voce",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.abilitazione_id}/{self.voce_id} = {self.livello}"


class ValutazioneCompetenzaStorico(models.Model):
    """Storico append-only delle valutazioni per competenza: chi, quando, da che livello a quale."""

    legacy_anagrafica_id = models.IntegerField(db_index=True)
    voce = models.ForeignKey(VoceMacchinaCatalogo, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    catalogo = models.ForeignKey(CompetenzaCatalogo, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="valutazioni")
    mansione = models.ForeignKey(CompetenzaSkm, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    competenza_nome = models.CharField(max_length=150, blank=True, default="")
    livello_prima = models.CharField(max_length=1, blank=True, default="")
    livello = models.CharField(max_length=1, blank=True, default="", help_text="Vuoto = livello tolto.")
    valutato_da = models.CharField(max_length=200, blank=True, default="")
    valutato_il = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-valutato_il", "-pk"]
        verbose_name = "Valutazione competenza (storico)"
        verbose_name_plural = "Valutazioni competenze (storico)"

    def __str__(self) -> str:
        return f"{self.legacy_anagrafica_id} {self.competenza_nome}: {self.livello_prima or '—'} → {self.livello or '—'}"


# ---------------------------------------------------------------------------
# Storico append-only (ricalca DipendenteQualificaStorico)
# ---------------------------------------------------------------------------
class AbilitazioneMacchinaStorico(models.Model):
    """Scatto datato di un'abilitazione (import/refresh/manuale). Append-only."""

    FONTE_IMPORT = "import"
    FONTE_REFRESH = "refresh"
    FONTE_MANUALE = "manuale"
    # Ricalcolo da competenze/requisiti (services.competenze_ricalcolo), senza un utente.
    FONTE_AUTOMATICO = "automatico"
    FONTE_CHOICES = [
        (FONTE_IMPORT, "Import baseline"),
        (FONTE_REFRESH, "Refresh semestrale"),
        (FONTE_MANUALE, "Manuale"),
        (FONTE_AUTOMATICO, "Ricalcolo automatico"),
    ]

    legacy_anagrafica_id = models.IntegerField(db_index=True)
    asset = models.ForeignKey(
        "assets.Asset", on_delete=models.PROTECT, related_name="abilitazioni_skm_storico",
        null=True, blank=True,
    )
    competenza = models.ForeignKey(
        CompetenzaSkm, on_delete=models.PROTECT, related_name="storico_abilitazioni",
        null=True, blank=True, help_text="Mansione (colonna skill matrix); per i processi senza asset.",
    )
    livello = models.CharField(max_length=1, choices=LivelloSkm.choices, blank=True, default="")
    data_rilevazione = models.DateField()
    fonte = models.CharField(max_length=10, choices=FONTE_CHOICES, default=FONTE_IMPORT)
    car_legacy_id = models.IntegerField(null=True, blank=True)
    note = models.CharField(max_length=255, blank=True, default="")
    registrato_il = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-data_rilevazione", "-id"]
        verbose_name = "Storico abilitazione macchina"
        verbose_name_plural = "Storico abilitazioni macchina"
        indexes = [
            models.Index(
                fields=["legacy_anagrafica_id", "asset", "data_rilevazione"],
                name="skm_idx_storico_persona_asset",
            ),
        ]

    def __str__(self) -> str:
        return f"[{self.legacy_anagrafica_id}] {self.asset_id} {self.data_rilevazione} = {self.livello}"


# ---------------------------------------------------------------------------
# Continuità operativa (regola finestra mesi da esecuzione reale di produzione)
# ---------------------------------------------------------------------------
class ProcessoCriticoContinuita(models.Model):
    """Catalogo processi soggetti a continuità operativa (Annual Proficiency)."""

    nome = models.CharField(max_length=150, unique=True)
    riferimento_normativo = models.CharField(max_length=200, blank=True, default="")
    finestra_mesi = models.PositiveSmallIntegerField(
        null=True, blank=True,
        help_text="Override della finestra di config (vuoto = usa config).",
    )
    preavviso_mesi = models.PositiveSmallIntegerField(null=True, blank=True)
    tipo_qualifica = models.ForeignKey(
        "anagrafica.TipoQualifica", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="processi_continuita",
    )
    attivo = models.BooleanField(default=True)
    note = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["nome"]
        verbose_name = "Processo critico (continuità)"
        verbose_name_plural = "Processi critici (continuità)"

    def __str__(self) -> str:
        return self.nome

    def finestra(self, config: "SkillMatrixConfig | None" = None) -> int:
        if self.finestra_mesi:
            return self.finestra_mesi
        return (config or SkillMatrixConfig.get_instance()).finestra_continuita_mesi

    def preavviso(self, config: "SkillMatrixConfig | None" = None) -> int:
        if self.preavviso_mesi:
            return self.preavviso_mesi
        return (config or SkillMatrixConfig.get_instance()).preavviso_continuita_mesi


class ContinuitaOperativa(models.Model):
    """Continuità di un dipendente su un processo critico."""

    STATO_MANTENUTA = "mantenuta"
    STATO_IN_SCADENZA = "in_scadenza"
    STATO_PERSA = "persa"
    STATO_NA = "na"

    legacy_anagrafica_id = models.IntegerField(db_index=True)
    processo = models.ForeignKey(
        ProcessoCriticoContinuita, on_delete=models.CASCADE, related_name="continuita",
    )
    ultima_esecuzione = models.DateField(
        null=True, blank=True,
        help_text="Ultima esecuzione reale di produzione (popolata in F5).",
    )
    abilitazione = models.ForeignKey(
        AbilitazioneMacchina, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="continuita",
        help_text="Abilitazione che viene sospesa se la continuità è persa.",
    )
    note = models.CharField(max_length=255, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["processo__nome", "legacy_anagrafica_id"]
        verbose_name = "Continuità operativa"
        verbose_name_plural = "Continuità operative"
        constraints = [
            models.UniqueConstraint(
                fields=["legacy_anagrafica_id", "processo"],
                name="skm_uniq_continuita_persona_processo",
            ),
        ]

    def __str__(self) -> str:
        return f"[{self.legacy_anagrafica_id}] {self.processo_id} -> {self.stato()}"

    def stato(self, oggi=None, config: "SkillMatrixConfig | None" = None) -> str:
        """Stato derivato: mantenuta / in_scadenza / persa / na."""
        if self.ultima_esecuzione is None:
            return self.STATO_NA
        oggi = oggi or timezone.localdate()
        config = config or SkillMatrixConfig.get_instance()
        finestra = self.processo.finestra(config)
        preavviso = self.processo.preavviso(config)
        # ~30,44 giorni/mese: sufficiente per la soglia mensile della norma.
        limite = self.ultima_esecuzione + timedelta(days=int(finestra * 30.44))
        soglia_preavviso = self.ultima_esecuzione + timedelta(days=int(preavviso * 30.44))
        if oggi > limite:
            return self.STATO_PERSA
        if oggi >= soglia_preavviso:
            return self.STATO_IN_SCADENZA
        return self.STATO_MANTENUTA


# ---------------------------------------------------------------------------
# Refresh semestrale (campagna CAR)
# ---------------------------------------------------------------------------
class CampagnaRefresh(models.Model):
    """Tornata di rivalutazione semestrale. Merito = SOLO CAR sul proprio reparto."""

    STATO_APERTA = "aperta"
    STATO_CHIUSA = "chiusa"
    STATO_CHOICES = [
        (STATO_APERTA, "Aperta"),
        (STATO_CHIUSA, "Chiusa"),
    ]

    periodo_inizio = models.DateField()
    periodo_fine = models.DateField(null=True, blank=True)
    scadenza = models.DateField(null=True, blank=True)
    reparto = models.CharField(max_length=120, blank=True, default="")
    area = models.CharField(max_length=120, blank=True, default="")
    avviatore_ruolo = models.CharField(
        max_length=120, blank=True, default="",
        help_text="Ruolo che innesca la tornata (solo trigger, NON approvatore).",
    )
    stato = models.CharField(max_length=10, choices=STATO_CHOICES, default=STATO_APERTA)
    note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-periodo_inizio", "-id"]
        verbose_name = "Campagna refresh"
        verbose_name_plural = "Campagne refresh"

    def __str__(self) -> str:
        return f"Refresh {self.periodo_inizio} ({self.reparto or self.area or 'tutti'})"


# ---------------------------------------------------------------------------
# Contatore "corsi attivati" (intero per dipendente, NON un livello)
# ---------------------------------------------------------------------------
class SkmCorsiAttivati(models.Model):
    """Contatore "corsi attivati" del MOD.187 (intero per dipendente)."""

    legacy_anagrafica_id = models.IntegerField(unique=True, db_index=True)
    numero = models.PositiveSmallIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Corsi attivati (contatore)"
        verbose_name_plural = "Corsi attivati (contatore)"

    def __str__(self) -> str:
        return f"[{self.legacy_anagrafica_id}] {self.numero}"


# ---------------------------------------------------------------------------
# Copertura minima (AS/EN 9100) — soglie configurabili (1.13)
# ---------------------------------------------------------------------------
class SogliaCopertura(models.Model):
    """Soglia di copertura minima **configurabile** per un ambito critico.

    Gli standard aeronautici (AS/EN 9100, Nadcap AC7xxx, EN 4179) impongono
    personale qualificato e competenza verificata ma **non** una percentuale/
    numero minimo fisso: le soglie sono definite dall'organizzazione o dal
    flow-down cliente. Qui una soglia dichiara «servono almeno ``minimo_abilitati``
    persone a livello ≥ ``livello_minimo`` su questo asset/processo/ambito»,
    attribuibile a una certificazione. La vista confronta soglia vs abilitati
    operativi (riuso resolver skill matrix) ed evidenzia i gap.

    (Terminologia UI: «AS/EN 9100», non «ISO 9100» che non esiste.)
    """

    nome = models.CharField(max_length=200)
    # Target: uno tra asset (macchina), processo qualificato o ambito libero
    # (ruolo/processo critico). ``clean()`` esige almeno un target.
    asset = models.ForeignKey(
        "assets.Asset", on_delete=models.CASCADE, null=True, blank=True,
        related_name="soglie_copertura",
    )
    processo = models.ForeignKey(
        "anagrafica.ProcessoQualificato", on_delete=models.CASCADE, null=True, blank=True,
        related_name="soglie_copertura",
    )
    descrizione_ambito = models.CharField(
        max_length=200, blank=True, default="",
        help_text="Ambito libero (ruolo/processo critico) quando non è un asset/processo.",
    )

    livello_minimo = models.CharField(
        max_length=1, choices=LivelloSkm.choices, default=LivelloSkm.AUTONOMO,
        help_text="Livello minimo (≥) che conta come «coperto» (solo per soglie su asset).",
    )
    minimo_abilitati = models.PositiveSmallIntegerField(
        default=2, help_text="Numero minimo di persone abilitate richiesto.",
    )
    certificazione = models.CharField(
        max_length=150, blank=True, default="",
        help_text="Certificazione/standard di riferimento (es. «AS/EN 9100», «NADCAP AC7101»).",
    )
    rif_normativo = models.CharField(max_length=200, blank=True, default="")
    attiva = models.BooleanField(default=True)
    ordine = models.PositiveSmallIntegerField(default=0)
    note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["ordine", "nome"]
        verbose_name = "Soglia copertura minima"
        verbose_name_plural = "Soglie copertura minima"

    def __str__(self) -> str:
        return self.nome

    def clean(self):
        from django.core.exceptions import ValidationError
        if not (self.asset_id or self.processo_id or (self.descrizione_ambito or "").strip()):
            raise ValidationError(
                "Indicare un target: asset, processo qualificato oppure un ambito libero."
            )

    @property
    def ambito_display(self) -> str:
        if self.asset_id:
            return f"Macchina: {self.asset}"
        if self.processo_id:
            return f"Processo: {self.processo}"
        return self.descrizione_ambito or "—"


# ---------------------------------------------------------------------------
# Emissioni del MOD.187 (MT CN 06 §8.4-8.5, 28/11/2026)
# ---------------------------------------------------------------------------
class EmissioneSkm(models.Model):
    """Un'emissione della Skill Matrix MOD.187: copia congelata, approvata e firmata.

    ``contenuto`` è la matrice com'era al momento dell'emissione (stessa struttura
    del PDF); ``impronte`` ha l'impronta di ogni reparto, per sapere se la matrice
    è cambiata dopo l'ultima emissione. Con la firma su portale accesa l'emissione
    nasce «in firma» (Redazione + Approvazione Direzione/RDD, ``timbri.firme``) e
    vale solo dopo l'ultima firma; con la firma spenta vale subito.
    """

    STATO_IN_FIRMA = "in_firma"
    STATO_EMESSA = "emessa"
    STATO_RESPINTA = "respinta"
    STATO_RITIRATA = "ritirata"
    STATO_CHOICES = [
        (STATO_IN_FIRMA, "In firma"),
        (STATO_EMESSA, "Emessa"),
        (STATO_RESPINTA, "Respinta"),
        (STATO_RITIRATA, "Ritirata"),
    ]

    numero = models.PositiveIntegerField(help_text="Progressivo delle emissioni.")
    reparto = models.CharField(max_length=120, blank=True, default="", help_text="Vuoto = tutti i reparti.")
    data_emissione = models.DateField()
    nota = models.TextField(blank=True, default="")
    contenuto = models.JSONField(default=dict)
    impronte = models.JSONField(default=dict, help_text="{reparto: SHA-256 della sua parte di matrice}.")
    stato = models.CharField(max_length=10, choices=STATO_CHOICES, default=STATO_IN_FIRMA, db_index=True)
    documento_firma_id = models.PositiveIntegerField(null=True, blank=True)
    approvata_da = models.CharField(max_length=200, blank=True, default="")
    emessa_il = models.DateTimeField(null=True, blank=True)
    creata_il = models.DateTimeField(auto_now_add=True)
    creata_da = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="+")

    class Meta:
        ordering = ["-numero"]
        verbose_name = "Emissione MOD.187"
        verbose_name_plural = "Emissioni MOD.187"

    def __str__(self) -> str:
        return f"MOD.187 n.{self.numero} {self.reparto or 'tutti i reparti'} ({self.get_stato_display()})"

    @property
    def ambito(self) -> str:
        return self.reparto or "Tutti i reparti"
