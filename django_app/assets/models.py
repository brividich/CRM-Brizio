from __future__ import annotations

import calendar
import logging
import math
import re
import uuid
from datetime import timedelta
from pathlib import Path
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, models
from django.utils import timezone
from django.utils.text import slugify

from .storage import (
    PlanimetrieStorage,
    PrivateAssetAdministrativeDeadlineStorage,
    PrivateAssetDocumentStorage,
    PrivatePeriodicCheckStorage,
)

logger = logging.getLogger(__name__)


class Asset(models.Model):
    TYPE_PC = "PC"
    TYPE_NOTEBOOK = "NOTEBOOK"
    TYPE_SERVER = "SERVER"
    TYPE_VM = "VM"
    TYPE_FIREWALL = "FIREWALL"
    TYPE_STAMPANTE = "STAMPANTE"
    TYPE_HW = "HW"
    TYPE_CNC = "CNC"
    TYPE_WORK_MACHINE = "WORK_MACHINE"
    TYPE_CARROPONTE = "CARROPONTE"
    TYPE_CCTV = "CCTV"
    TYPE_FONIA = "FONIA"
    TYPE_CHEMICAL = "PRODOTTO_CHIMICO"
    TYPE_OTHER = "OTHER"

    TYPE_CHOICES = [
        (TYPE_PC, "PC"),
        (TYPE_NOTEBOOK, "Portatile"),
        (TYPE_SERVER, "Server"),
        (TYPE_VM, "Macchina virtuale"),
        (TYPE_FIREWALL, "Firewall"),
        (TYPE_STAMPANTE, "Stampante"),
        (TYPE_HW, "Dispositivo"),
        (TYPE_FONIA, "Fonia"),
        (TYPE_CNC, "CNC"),
        (TYPE_WORK_MACHINE, "Macchina di lavoro"),
        (TYPE_CARROPONTE, "Carroponte"),
        (TYPE_CCTV, "Videosorveglianza"),
        (TYPE_CHEMICAL, "Prodotto chimico"),
        (TYPE_OTHER, "Altro"),
    ]

    STATUS_IN_STOCK = "IN_STOCK"
    STATUS_IN_USE = "IN_USE"
    STATUS_IN_REPAIR = "IN_REPAIR"
    STATUS_RETIRED = "RETIRED"
    STATUS_CHOICES = [
        (STATUS_IN_STOCK, "In magazzino"),
        (STATUS_IN_USE, "In uso"),
        (STATUS_IN_REPAIR, "In riparazione"),
        (STATUS_RETIRED, "Dismesso"),
    ]
    # Tono del badge di stato (classe ``as-badge--<tono>``): definito solo qui,
    # cosi' ogni pagina mostra la stessa etichetta con lo stesso colore.
    STATUS_TONES = {
        STATUS_IN_USE: "ok",
        STATUS_IN_STOCK: "muted",
        STATUS_IN_REPAIR: "danger",
        STATUS_RETIRED: "warn",
    }

    asset_tag = models.CharField(max_length=32, unique=True)
    internal_number = models.CharField(max_length=64, blank=True, default="", db_index=True)
    name = models.CharField(max_length=255)
    # Sigla con cui l'asset e' riconosciuto in azienda («DM11», «AGV1», «MK2»): testo libero, non univoco.
    acronimo = models.CharField(
        max_length=32,
        blank=True,
        default="",
        db_index=True,
        verbose_name="Acronimo",
        help_text="Sigla con cui l'asset è riconosciuto in azienda (es. DM11, AGV1, MK2).",
    )
    asset_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default=TYPE_OTHER)
    # Link 1:1 all'anagrafica chimica (fonte unica in schede_sicurezza) per gli asset
    # di tipo "Prodotto chimico". String-ref per evitare cicli di import.
    prodotto_chimico = models.OneToOneField(
        "schede_sicurezza.ProdottoChimico",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="asset_container",
    )
    asset_category = models.ForeignKey(
        "AssetCategory",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assets",
    )
    reparto = models.CharField(max_length=120, blank=True, default="")
    manufacturer = models.CharField(max_length=120, null=True, blank=True)
    model = models.CharField(max_length=120, null=True, blank=True)
    serial_number = models.CharField(max_length=120, null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_IN_USE)
    purchase_date = models.DateField(null=True, blank=True)
    production_date = models.DateField(null=True, blank=True)
    warranty_end = models.DateField(null=True, blank=True, verbose_name="Fine garanzia")
    notes = models.TextField(blank=True, default="")
    foto_targhetta = models.ImageField(
        upload_to="assets/targhette/",
        null=True,
        blank=True,
        verbose_name="Foto targhetta",
        help_text="Foto della targhetta identificativa della macchina, mostrata in cima alla scheda dell'asset.",
    )
    immagine = models.ImageField(
        upload_to="assets/immagini/",
        null=True,
        blank=True,
        verbose_name="Immagine asset",
        help_text="Foto o immagine dell'asset, mostrata come icona in cima alla scheda.",
    )
    # Solo per gli switch: prefisso delle porte dell'inventario (es. "A0" per A0.1.37).
    # I punti rete senza switch indicato con quel prefisso appartengono a questo switch
    # (services/rete_switch.py); uno switch_name esplicito vince sempre.
    switch_prefisso_porte = models.CharField(
        max_length=20,
        blank=True,
        default="",
        db_index=True,
        verbose_name="Prefisso porte switch",
    )
    # Cos'e' l'apparato nel rack: solo uno switch serve le porte del rack (prefisso e membro).
    # Vuoto = dedotto da matricola e nome (services/rete_switch.tipo_apparato).
    RETE_SWITCH = "SWITCH"
    RETE_FIREWALL = "FIREWALL"
    RETE_STORAGE = "STORAGE"
    RETE_SERVER = "SERVER"
    RETE_ALTRO = "ALTRO"
    RETE_TIPO_CHOICES = [
        (RETE_SWITCH, "Switch"),
        (RETE_FIREWALL, "Firewall / router"),
        (RETE_STORAGE, "SAN / NAS"),
        (RETE_SERVER, "Server"),
        (RETE_ALTRO, "Altro (UPS, videoregistratore…)"),
    ]
    rete_tipo = models.CharField(
        max_length=10,
        blank=True,
        default="",
        choices=RETE_TIPO_CHOICES,
        verbose_name="Tipo di apparato di rete",
    )
    rete_porte = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        verbose_name="Numero di porte di rete",
        help_text="Porte di un'unità. Vuoto = letto dal modello (es. 2530-48G = 48).",
    )
    # Solo per gli switch: rack (armadio) in cui sta e numero del membro dello stack
    # ("2" per le porte A0.2.x). Membro vuoto = lo switch serve tutte le porte del prefisso.
    rack = models.ForeignKey(
        "RackRete",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="switch",
        verbose_name="Rack",
    )
    switch_membro = models.CharField(
        max_length=10,
        blank=True,
        default="",
        verbose_name="Membro dello stack",
    )
    part_145 = models.BooleanField(
        default=False,
        verbose_name="Rientra in PART 145",
        help_text="Indica se l'asset rientra nel regolamento aeronautico PART 145.",
    )
    # Attrezzature dei processi qualificati MOD.128 (gestite dal dettaglio processo).
    # Con part_145 l'asset e' comunque attrezzatura dei processi in regime PART145
    # (services/part145.py), anche senza riga qui.
    processi_qualificati = models.ManyToManyField(
        "anagrafica.ProcessoQualificato",
        blank=True,
        related_name="attrezzature",
        verbose_name="Processi qualificati",
    )
    public_qr_token = models.CharField(max_length=64, unique=True, null=True, blank=True, db_index=True)
    # Link pubblico del QR opt-in (audit B3): nasce spento e senza token; lo
    # abilita solo un utente con permesso (services/asset_qr.abilita_link_pubblico).
    public_qr_enabled = models.BooleanField(default=False)
    extra_columns = models.JSONField(default=dict, blank=True)
    source_key = models.CharField(max_length=64, unique=True, null=True, blank=True, db_index=True)
    assigned_legacy_user_id = models.IntegerField(null=True, blank=True, db_index=True)
    assignment_to = models.CharField(max_length=200, blank=True, default="")
    assignment_reparto = models.CharField(max_length=120, blank=True, default="")
    assignment_location = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "asset_tag", "id"]
        # Filtri usati ovunque (dismessi esclusi, perimetro per reparto, tipo asset).
        indexes = [
            models.Index(fields=["status"], name="idx_asset_status"),
            models.Index(fields=["reparto"], name="idx_asset_reparto"),
            models.Index(fields=["asset_type"], name="idx_asset_type"),
        ]

    def __str__(self) -> str:
        return f"{self.asset_tag} - {self.name}"

    @property
    def category_label(self) -> str:
        if self.asset_category_id and getattr(self.asset_category, "label", ""):
            return self.asset_category.label
        return self.get_asset_type_display()

    @property
    def category_initial(self) -> str:
        label = self.category_label
        return label[:1].upper() if label else "A"

    @classmethod
    def default_chemical_category(cls) -> "AssetCategory | None":
        """Categoria asset da agganciare agli asset di tipo "Prodotto chimico".

        Senza asset_category, category_label ricade su get_asset_type_display()
        (l'etichetta del tipo, es. "Prodotto chimico" al singolare) invece della
        categoria reale creata in "Impostazioni asset" (es. "Prodotti chimici").

        Cerca prima per `base_asset_type` (fonte autoritativa se la categoria è
        stata configurata esplicitamente). Se nessuna categoria lo ha impostato
        — caso reale: `classify_asset_type` non riconosceva "chimic*" come
        parola chiave, quindi una categoria "Prodotti Chimici" creata prima di
        quel fix resta con `base_asset_type` di default ("Altro") — ripiega
        sul nome della categoria, per non lasciare l'asset senza categoria solo
        perché un campo di configurazione non è stato (o non poteva essere)
        impostato correttamente a monte.
        """
        by_type = (
            AssetCategory.objects.filter(is_active=True, base_asset_type=cls.TYPE_CHEMICAL)
            .order_by("sort_order", "label", "id")
            .first()
        )
        if by_type:
            return by_type
        return (
            AssetCategory.objects.filter(is_active=True, label__icontains="chimic")
            .order_by("sort_order", "label", "id")
            .first()
        )

    def _asset_tag_prefix(self) -> str:
        asset_type = self.asset_type
        # Le categorie di inventario create dagli utenti possono rimanere con
        # base_asset_type=OTHER (default storico). Usa comunque la categoria
        # PC per scegliere il prefisso IT quando il tipo tecnico non è stato
        # classificato.
        if asset_type == self.TYPE_OTHER and self.asset_category_id:
            category = self.asset_category
            labels = [category.label]
            if category.parent_id:
                labels.append(category.parent.label)
            from .services.asset_catalog_import import classify_asset_type

            inferred_type = self.TYPE_OTHER
            for label in labels:
                inferred_type = classify_asset_type(label)
                if inferred_type != self.TYPE_OTHER:
                    break
            asset_type = inferred_type

        if asset_type in {
            self.TYPE_PC,
            self.TYPE_NOTEBOOK,
            self.TYPE_SERVER,
            self.TYPE_VM,
            self.TYPE_FIREWALL,
            self.TYPE_STAMPANTE,
            self.TYPE_HW,
            self.TYPE_FONIA,
        }:
            return "IT"
        if asset_type == self.TYPE_CNC:
            return "CNC"
        if asset_type == self.TYPE_WORK_MACHINE:
            return "ML"
        if asset_type == self.TYPE_CARROPONTE:
            return "CP"
        if asset_type == self.TYPE_CCTV:
            return "CCTV"
        return "AST"

    def _generate_asset_tag(self) -> str:
        prefix = self._asset_tag_prefix()
        pattern = re.compile(rf"^{re.escape(prefix)}-(\d{{6}})$")
        max_num = 0
        for tag in Asset.objects.filter(asset_tag__startswith=f"{prefix}-").values_list("asset_tag", flat=True):
            match = pattern.match(tag or "")
            if not match:
                continue
            max_num = max(max_num, int(match.group(1)))
        for offset in range(1, 5000):
            candidate = f"{prefix}-{max_num + offset:06d}"
            if not Asset.objects.filter(asset_tag=candidate).exists():
                return candidate
        return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"

    def save(self, *args, **kwargs):
        if self.source_key == "":
            self.source_key = None
        # Nessun token QR pubblico implicito: lo crea solo l'abilitazione esplicita
        # (services/asset_qr.py). Gli asset esistenti conservano il proprio token.
        # N. interno opt-in: nessuna auto-assegnazione. Il progressivo si "prende"
        # su richiesta esplicita dal form (bottone "Assegna progressivo", endpoint
        # assets:internal_number_next). Campo vuoto → salva vuoto.
        if self.asset_tag:
            return super().save(*args, **kwargs)
        for _ in range(3):
            self.asset_tag = self._generate_asset_tag()
            try:
                return super().save(*args, **kwargs)
            except IntegrityError as exc:
                if "asset_tag" not in str(exc).lower():
                    raise
                self.asset_tag = ""
        return super().save(*args, **kwargs)

    # ── Completezza scheda ───────────────────────────────────────────────────
    # Campi anagrafici "core" sempre rilevanti per la completezza, con etichetta
    # leggibile. L'assegnatario è valutato a parte (più sorgenti possibili).
    _COMPLETENESS_CORE_FIELDS = (
        ("name", "Nome"),
        ("serial_number", "Numero di serie"),
        ("manufacturer", "Produttore"),
        ("model", "Modello"),
        ("reparto", "Reparto"),
        ("purchase_date", "Data acquisto"),
    )

    def _has_assignment(self) -> bool:
        return bool((self.assignment_to or "").strip()) or bool(self.assigned_legacy_user_id)

    def completeness(self, category_fields=None) -> dict:
        """Valuta la completezza della scheda: campi core + category field richiesti.

        Ritorna {"total", "filled", "pct", "missing": [label, ...]}. I campi
        BOOL dei category field sono esclusi (un Sì/No non è un "dato mancante").
        ``category_fields`` può essere passato già caricato (per liste/report) per
        evitare una query per asset; se omesso viene letto al volo (0 se nessuna
        categoria).
        """
        missing: list[str] = []
        total = 0
        filled = 0

        for attr, label in self._COMPLETENESS_CORE_FIELDS:
            total += 1
            value = getattr(self, attr, None)
            if value not in (None, ""):
                filled += 1
            else:
                missing.append(label)

        total += 1
        if self._has_assignment():
            filled += 1
        else:
            missing.append("Assegnatario")

        if category_fields is None:
            if self.asset_category_id:
                category_fields = [
                    f for f in self.asset_category.category_fields.all()
                    if f.is_active and f.is_required
                ]
            else:
                category_fields = []

        extra = self.extra_columns if isinstance(self.extra_columns, dict) else {}
        for field_def in category_fields:
            if not getattr(field_def, "is_required", False) or not getattr(field_def, "is_active", True):
                continue
            if field_def.field_type == AssetCategoryField.TYPE_BOOL:
                continue
            total += 1
            raw = extra.get(field_def.code)
            if str(raw or "").strip():
                filled += 1
            else:
                missing.append(field_def.label)

        pct = int(round(100 * filled / total)) if total else 100
        return {"total": total, "filled": filled, "pct": pct, "missing": missing}

    @property
    def completeness_pct(self) -> int:
        return self.completeness()["pct"]


# Dispositivi IT: li assegna l'IT a una persona. Tutto il resto (macchine, impianti,
# carroponti, prodotti chimici e ogni tipo futuro) risponde al reparto di installazione.
IT_DEVICE_TYPES = [
    Asset.TYPE_PC,
    Asset.TYPE_NOTEBOOK,
    Asset.TYPE_SERVER,
    Asset.TYPE_VM,
    Asset.TYPE_FIREWALL,
    Asset.TYPE_STAMPANTE,
    Asset.TYPE_HW,
    Asset.TYPE_FONIA,
    Asset.TYPE_CCTV,
]


class AssetCustomField(models.Model):
    TYPE_TEXT = "TEXT"
    TYPE_NUMBER = "NUMBER"
    TYPE_DATE = "DATE"
    TYPE_BOOL = "BOOL"
    TYPE_CHOICES = [
        (TYPE_TEXT, "Testo"),
        (TYPE_NUMBER, "Numero"),
        (TYPE_DATE, "Data"),
        (TYPE_BOOL, "Si/No"),
    ]

    code = models.SlugField(max_length=80, unique=True)
    label = models.CharField(max_length=120)
    field_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default=TYPE_TEXT)
    sort_order = models.IntegerField(default=100)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "label", "id"]

    def __str__(self) -> str:
        return f"{self.label} ({self.code})"


class AssetCategory(models.Model):
    code = models.SlugField(max_length=80, unique=True)
    label = models.CharField(max_length=120)
    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="children",
    )
    base_asset_type = models.CharField(max_length=20, choices=Asset.TYPE_CHOICES, default=Asset.TYPE_OTHER, db_index=True)
    description = models.TextField(blank=True, default="")
    # Parole comuni con cui la gente cerca gli asset della categoria (es. «Chiller»
    # → «condizionatore, clima»): le usa la ricerca asset del ticket.
    sinonimi = models.CharField(max_length=255, blank=True, default="")
    detail_specs_title = models.CharField(max_length=120, blank=True, default="")
    detail_profile_title = models.CharField(max_length=120, blank=True, default="")
    detail_assignment_title = models.CharField(max_length=120, blank=True, default="")
    detail_timeline_title = models.CharField(max_length=120, blank=True, default="")
    detail_maintenance_title = models.CharField(max_length=120, blank=True, default="")
    detail_timeline_manual_enabled = models.BooleanField(
        default=True,
        help_text="Consente l'inserimento manuale di voci nella timeline di vita degli asset di questa categoria.",
    )
    sort_order = models.IntegerField(default=100)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "label", "id"]
        indexes = [
            models.Index(fields=["parent", "label"], name="assetcat_parent_label_idx"),
        ]

    def __str__(self) -> str:
        return self.label

class AssetListOption(models.Model):
    FIELD_REPARTO = "reparto"
    FIELD_MANUFACTURER = "manufacturer"
    FIELD_MODEL = "model"
    FIELD_ASSIGNMENT_TO = "assignment_to"
    FIELD_ASSIGNMENT_REPARTO = "assignment_reparto"
    FIELD_ASSIGNMENT_LOCATION = "assignment_location"

    FIELD_CHOICES = [
        (FIELD_REPARTO, "Reparto"),
        (FIELD_MANUFACTURER, "Produttore"),
        (FIELD_MODEL, "Modello"),
        (FIELD_ASSIGNMENT_TO, "Assegnato a"),
        (FIELD_ASSIGNMENT_REPARTO, "Reparto assegnazione"),
        (FIELD_ASSIGNMENT_LOCATION, "Posizione assegnazione"),
    ]

    field_key = models.CharField(max_length=50, choices=FIELD_CHOICES, db_index=True)
    value = models.CharField(max_length=200)
    sort_order = models.IntegerField(default=100)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["field_key", "sort_order", "value", "id"]
        constraints = [
            models.UniqueConstraint(fields=["field_key", "value"], name="uniq_asset_listoption_field_value"),
        ]

    def __str__(self) -> str:
        return f"{self.get_field_key_display()}: {self.value}"


class AssetActionButton(models.Model):
    ZONE_HEADER = "HEADER"
    ZONE_QUICK = "QUICK"
    ZONE_CHOICES = [
        (ZONE_HEADER, "Intestazione"),
        (ZONE_QUICK, "Azioni rapide"),
    ]

    TYPE_LINK = "LINK"
    TYPE_PRINT = "PRINT"
    TYPE_REFRESH = "REFRESH"
    ACTION_CHOICES = [
        (TYPE_LINK, "Collegamento"),
        (TYPE_PRINT, "Stampa"),
        (TYPE_REFRESH, "Aggiorna"),
    ]

    STYLE_DEFAULT = "DEFAULT"
    STYLE_PRIMARY = "PRIMARY"
    STYLE_SECONDARY = "SECONDARY"
    STYLE_DANGER = "DANGER"
    STYLE_CHOICES = [
        (STYLE_DEFAULT, "Predefinito"),
        (STYLE_PRIMARY, "Primario"),
        (STYLE_SECONDARY, "Secondario"),
        (STYLE_DANGER, "Pericolo"),
    ]

    code = models.SlugField(max_length=80, unique=True)
    zone = models.CharField(max_length=20, choices=ZONE_CHOICES, default=ZONE_QUICK, db_index=True)
    label = models.CharField(max_length=120)
    action_type = models.CharField(max_length=20, choices=ACTION_CHOICES, default=TYPE_LINK)
    target = models.CharField(
        max_length=500,
        blank=True,
        default="",
        help_text="URL/path con placeholder: {asset_id}, {asset_tag}, {asset_name}",
    )
    style = models.CharField(max_length=20, choices=STYLE_CHOICES, default=STYLE_DEFAULT)
    sort_order = models.IntegerField(default=100)
    open_in_new_tab = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["zone", "sort_order", "label", "id"]

    def __str__(self) -> str:
        return f"{self.get_zone_display()} - {self.label}"


class AssetDetailField(models.Model):
    SECTION_METRICS = "METRICS"
    SECTION_SPECS = "SPECS"
    SECTION_PROFILE = "PROFILE"
    SECTION_ASSIGNMENT = "ASSIGNMENT"
    SECTION_CHOICES = [
        (SECTION_METRICS, "Metriche evidenza"),
        (SECTION_SPECS, "Specifiche tecniche"),
        (SECTION_PROFILE, "Profilo asset"),
        (SECTION_ASSIGNMENT, "Responsabile attuale"),
    ]

    SCOPE_ALL = "ALL"
    SCOPE_STANDARD = "STANDARD"
    SCOPE_WORK_MACHINE = "WORK_MACHINE"
    SCOPE_CHOICES = [
        (SCOPE_ALL, "Tutti gli asset"),
        (SCOPE_STANDARD, "Asset standard"),
        (SCOPE_WORK_MACHINE, "Macchine di lavoro"),
    ]

    FORMAT_AUTO = "AUTO"
    FORMAT_TEXT = "TEXT"
    FORMAT_BOOL = "BOOL"
    FORMAT_DATE = "DATE"
    FORMAT_MM = "MM"
    FORMAT_BAR = "BAR"
    FORMAT_CHOICES = [
        (FORMAT_AUTO, "Automatico"),
        (FORMAT_TEXT, "Testo"),
        (FORMAT_BOOL, "Si/No"),
        (FORMAT_DATE, "Data"),
        (FORMAT_MM, "Millimetri"),
        (FORMAT_BAR, "Bar"),
    ]
    CARD_THIRD = "THIRD"
    CARD_HALF = "HALF"
    CARD_WIDE = "WIDE"
    CARD_FULL = "FULL"
    CARD_SIZE_CHOICES = [
        (CARD_THIRD, "Compatta"),
        (CARD_HALF, "Media"),
        (CARD_WIDE, "Ampia"),
        (CARD_FULL, "Piena"),
    ]

    code = models.SlugField(max_length=80, unique=True)
    label = models.CharField(max_length=120)
    section = models.CharField(max_length=20, choices=SECTION_CHOICES, default=SECTION_SPECS, db_index=True)
    asset_scope = models.CharField(max_length=20, choices=SCOPE_CHOICES, default=SCOPE_ALL, db_index=True)
    source_ref = models.CharField(
        max_length=120,
        help_text="Formato origine: asset:manufacturer, work_machine:x_mm, it:cpu, custom:rack, computed:travel_xyz",
    )
    value_format = models.CharField(max_length=20, choices=FORMAT_CHOICES, default=FORMAT_AUTO)
    card_size = models.CharField(max_length=12, choices=CARD_SIZE_CHOICES, default=CARD_THIRD)
    sort_order = models.IntegerField(default=100)
    show_if_empty = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["section", "asset_scope", "sort_order", "label", "id"]

    def __str__(self) -> str:
        return f"{self.get_section_display()} - {self.label}"


class AssetDetailSectionLayout(models.Model):
    SECTION_SPECS = "SPECS"
    SECTION_TIMELINE = "TIMELINE"
    SECTION_MAINTENANCE = "MAINTENANCE"
    SECTION_TICKETS = "TICKETS"
    SECTION_PROFILE = "PROFILE"
    SECTION_LICENSES = "LICENSES"
    SECTION_PERIODIC = "PERIODIC"
    SECTION_QR = "QR"
    SECTION_QUICK_ACTIONS = "QUICK_ACTIONS"
    SECTION_ASSIGNMENT = "ASSIGNMENT"
    SECTION_MAP = "MAP"
    SECTION_DOCUMENTS = "DOCUMENTS"
    SECTION_CHOICES = [
        (SECTION_SPECS, "Specifiche tecniche"),
        (SECTION_TIMELINE, "Timeline ciclo di vita"),
        (SECTION_MAINTENANCE, "Registro manutenzione"),
        (SECTION_TICKETS, "Ticket collegati"),
        (SECTION_PROFILE, "Profilo asset"),
        (SECTION_LICENSES, "Licenze software"),
        (SECTION_PERIODIC, "Manutenzione periodica"),
        (SECTION_QR, "QR asset"),
        (SECTION_QUICK_ACTIONS, "Azioni rapide"),
        (SECTION_ASSIGNMENT, "Responsabile attuale"),
        (SECTION_MAP, "Posizione in officina"),
        (SECTION_DOCUMENTS, "Documenti"),
    ]

    SIZE_THIRD = AssetDetailField.CARD_THIRD
    SIZE_HALF = AssetDetailField.CARD_HALF
    SIZE_WIDE = AssetDetailField.CARD_WIDE
    SIZE_FULL = AssetDetailField.CARD_FULL
    SIZE_CHOICES = AssetDetailField.CARD_SIZE_CHOICES

    code = models.CharField(max_length=24, choices=SECTION_CHOICES, unique=True)
    grid_size = models.CharField(max_length=12, choices=SIZE_CHOICES, default=SIZE_HALF)
    sort_order = models.IntegerField(default=100)
    is_visible = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self) -> str:
        return self.get_code_display()


class AssetListLayout(models.Model):
    CONTEXT_ALL = "all"
    CONTEXT_DEVICES = "devices"
    CONTEXT_SERVERS = "servers"
    CONTEXT_WORKSTATIONS = "workstations"
    CONTEXT_NETWORK = "network"
    CONTEXT_VIRTUAL_MACHINES = "virtual_machines"
    CONTEXT_CCTV = "cctv"
    CONTEXT_CHOICES = [
        (CONTEXT_ALL, "Inventario completo"),
        (CONTEXT_DEVICES, "Dispositivi"),
        (CONTEXT_SERVERS, "Server"),
        (CONTEXT_WORKSTATIONS, "Postazioni di lavoro"),
        (CONTEXT_NETWORK, "Rete"),
        (CONTEXT_VIRTUAL_MACHINES, "Macchine virtuali"),
        (CONTEXT_CCTV, "Videosorveglianza"),
    ]

    context_key = models.CharField(max_length=32, choices=CONTEXT_CHOICES, unique=True)
    visible_columns = models.JSONField(default=list, blank=True)
    sort_order = models.IntegerField(default=100)
    is_customized = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self) -> str:
        return self.get_context_key_display()


class AssetCategoryField(models.Model):
    TYPE_TEXT = "TEXT"
    TYPE_TEXTAREA = "TEXTAREA"
    TYPE_NUMBER = "NUMBER"
    TYPE_DATE = "DATE"
    TYPE_BOOL = "BOOL"
    TYPE_CHOICES = [
        (TYPE_TEXT, "Testo"),
        (TYPE_TEXTAREA, "Testo lungo"),
        (TYPE_NUMBER, "Numero"),
        (TYPE_DATE, "Data"),
        (TYPE_BOOL, "Si/No"),
    ]

    category = models.ForeignKey(AssetCategory, on_delete=models.CASCADE, related_name="category_fields")
    code = models.SlugField(max_length=80, unique=True)
    label = models.CharField(max_length=120)
    field_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default=TYPE_TEXT)
    detail_section = models.CharField(
        max_length=20,
        choices=AssetDetailField.SECTION_CHOICES,
        default=AssetDetailField.SECTION_SPECS,
        db_index=True,
    )
    detail_value_format = models.CharField(
        max_length=20,
        choices=AssetDetailField.FORMAT_CHOICES,
        default=AssetDetailField.FORMAT_AUTO,
    )
    detail_card_size = models.CharField(
        max_length=12,
        choices=AssetDetailField.CARD_SIZE_CHOICES,
        default=AssetDetailField.CARD_THIRD,
    )
    placeholder = models.CharField(max_length=160, blank=True, default="")
    help_text = models.CharField(max_length=255, blank=True, default="")
    sort_order = models.IntegerField(default=100)
    is_required = models.BooleanField(default=False)
    show_in_form = models.BooleanField(default=True)
    show_in_detail = models.BooleanField(default=True)
    show_if_empty = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["category__sort_order", "category__label", "sort_order", "label", "id"]

    def __str__(self) -> str:
        return f"{self.category.label} - {self.label}"


class AssetSidebarButton(models.Model):
    SECTION_MAIN = "MAIN"
    SECTION_ANALYTICS = "ANALYTICS"
    SECTION_OPERATIONS = "OPERATIONS"
    # Le categorie non sono destinazioni ma filtri sull'inventario: tredici radici
    # come voci di primo livello sommergevano le pagine vere. Sezione propria, in
    # fondo, dove si cerca un tipo di macchina invece di navigare.
    SECTION_CATEGORIES = "CATEGORIES"
    # IT e rete: licenze, software, indirizzi e rack stavano in «Configurazione»
    # della Manutenzione, mescolati a piani e fornitori (migrazione 0156).
    SECTION_IT = "IT"
    SECTION_CHOICES = [
        (SECTION_MAIN, "Inventario"),
        (SECTION_OPERATIONS, "Manutenzione e officina"),
        (SECTION_IT, "IT e rete"),
        (SECTION_ANALYTICS, "Analisi e rischio"),
        (SECTION_CATEGORIES, "Inventario per categoria"),
    ]

    code = models.SlugField(max_length=80, unique=True)
    section = models.CharField(max_length=20, choices=SECTION_CHOICES, default=SECTION_MAIN, db_index=True)
    parent = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="children",
    )
    label = models.CharField(max_length=120)
    target_url = models.CharField(
        max_length=500,
        blank=True,
        default="",
        help_text="URL o route prefissata con django: (es. django:assets:asset_list). Supporta {rows}.",
    )
    active_match = models.CharField(
        max_length=200,
        blank=True,
        default="",
        help_text="Substring opzionale per marcare il pulsante come attivo (es. asset_type=SERVER).",
    )
    is_subitem = models.BooleanField(default=False)
    sort_order = models.IntegerField(default=100)
    is_visible = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["section", "sort_order", "label", "id"]

    def __str__(self) -> str:
        return f"{self.get_section_display()} - {self.label}"

    def save(self, *args, **kwargs):
        if self.parent_id:
            parent = self.parent or AssetSidebarButton.objects.filter(pk=self.parent_id).only("section").first()
            if parent is not None:
                self.section = parent.section
                self.is_subitem = True
        super().save(*args, **kwargs)


class AssetEndpoint(models.Model):
    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="endpoints")
    endpoint_name = models.CharField(max_length=255, blank=True, default="")
    vlan = models.PositiveIntegerField(null=True, blank=True)
    ip = models.CharField(max_length=80, null=True, blank=True)
    switch_name = models.CharField(max_length=120, blank=True, default="")
    switch_port = models.CharField(max_length=120, blank=True, default="")
    punto = models.CharField(max_length=120, blank=True, default="")
    # MAC dichiarato, normalizzato aa:bb:cc:dd:ee:ff (services/mac.py): si confronta
    # con quello letto via SNMP senza mai essere sovrascritto dal monitoraggio.
    mac = models.CharField(max_length=17, blank=True, default="", db_index=True)
    # Un PC puo' avere un IP via cavo e uno via Wi-Fi: il Wi-Fi non occupa porte di switch.
    MEZZO_CAVO = "CAVO"
    MEZZO_WIFI = "WIFI"
    MEZZO_CHOICES = [(MEZZO_CAVO, "Cavo (LAN)"), (MEZZO_WIFI, "Wi-Fi")]
    mezzo = models.CharField(max_length=5, choices=MEZZO_CHOICES, default=MEZZO_CAVO, verbose_name="Collegamento")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["asset", "endpoint_name", "vlan", "ip"],
                name="uniq_asset_endpoint",
            )
        ]
        ordering = ["asset_id", "endpoint_name", "vlan", "ip"]

    def __str__(self) -> str:
        parts = [self.endpoint_name or self.asset.name]
        if self.vlan is not None:
            parts.append(f"VLAN {self.vlan}")
        if self.ip:
            parts.append(self.ip)
        return " | ".join(parts)

    def save(self, *args, **kwargs):
        from .services.mac import normalizza_mac

        self.mac = normalizza_mac(self.mac)
        super().save(*args, **kwargs)


class AssetITDetails(models.Model):
    asset = models.OneToOneField(Asset, on_delete=models.CASCADE, related_name="it_details")
    os = models.CharField(max_length=120, blank=True, default="")
    cpu = models.CharField(max_length=120, blank=True, default="")
    ram = models.CharField(max_length=120, blank=True, default="")
    disco = models.CharField(max_length=120, blank=True, default="")
    domain_joined = models.BooleanField(default=False)
    edr_enabled = models.BooleanField(default=False)
    ad360_managed = models.BooleanField(default=False)
    office_2fa_enabled = models.BooleanField(default=False)
    bios_pwd_set = models.BooleanField(default=False)
    vault_ref = models.CharField(max_length=200, blank=True, default="")

    def __str__(self) -> str:
        return f"ITDetails<{self.asset.asset_tag}>"


class AssetComponent(models.Model):
    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="components")
    code = models.CharField(max_length=80, blank=True, default="")
    name = models.CharField(max_length=200)
    component_type = models.CharField(max_length=120, blank=True, default="")
    serial_number = models.CharField(max_length=120, blank=True, default="")
    manufacturer = models.CharField(max_length=120, blank=True, default="")
    model = models.CharField(max_length=120, blank=True, default="")
    installed_on = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["asset__name", "-is_active", "name", "code", "id"]
        verbose_name = "Componente asset"
        verbose_name_plural = "Componenti asset"

    def __str__(self) -> str:
        if self.code:
            return f"{self.asset.asset_tag} - {self.code} - {self.name}"
        return f"{self.asset.asset_tag} - {self.name}"

    def clean(self):
        self.code = (self.code or "").strip()
        self.name = (self.name or "").strip()
        if not self.name:
            raise ValidationError({"name": "Inserisci il nome del componente."})
        if self.asset_id and self.code:
            duplicate_qs = AssetComponent.objects.filter(asset_id=self.asset_id, code__iexact=self.code)
            if self.pk:
                duplicate_qs = duplicate_qs.exclude(pk=self.pk)
            if duplicate_qs.exists():
                raise ValidationError({"code": "Esiste gia un componente con questo codice per questo asset."})


# Scadenze manuali amministrative o tecniche: convivono con PeriodicVerification
# ma non la sostituiscono, perche non gestiscono ricorrenze.
class AssetAdministrativeDeadline(models.Model):
    TYPE_REVISION = "REVISION"
    TYPE_CERTIFICATE = "CERTIFICATE"
    TYPE_ADMINISTRATIVE = "ADMINISTRATIVE"
    TYPE_TECHNICAL = "TECHNICAL"
    TYPE_OTHER = "OTHER"
    TYPE_CHOICES = [
        (TYPE_REVISION, "Revisione"),
        (TYPE_CERTIFICATE, "Certificato"),
        (TYPE_ADMINISTRATIVE, "Scadenza amministrativa"),
        (TYPE_TECHNICAL, "Scadenza tecnica"),
        (TYPE_OTHER, "Altro"),
    ]

    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="administrative_deadlines")
    component = models.ForeignKey(
        "AssetComponent",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="administrative_deadlines",
    )
    deadline_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default=TYPE_ADMINISTRATIVE, db_index=True)
    title = models.CharField(max_length=200)
    reference_code = models.CharField(max_length=120, blank=True, default="")
    issuer = models.CharField(max_length=200, blank=True, default="")
    # Ditta che fa il rinnovo o la verifica: la scadenza compare nella scheda del fornitore.
    fornitore = models.ForeignKey(
        "anagrafica.Fornitore", on_delete=models.SET_NULL, null=True, blank=True, related_name="scadenze_asset",
    )
    issued_on = models.DateField(null=True, blank=True)
    due_date = models.DateField(db_index=True)
    warning_days = models.PositiveIntegerField(default=30)
    recurrence_months = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="Ogni quanti mesi si rinnova: alla registrazione la prossima scadenza si calcola da sola.",
    )
    is_active = models.BooleanField(default=True, db_index=True)
    notes = models.TextField(blank=True, default="")
    # Spostata nei piani di manutenzione («Sposta nei piani»): fa fede il piano. La riga
    # resta, non attiva, con il suo storico; le occorrenze del piano non sono sue copie.
    moved_to_plan = models.ForeignKey(
        "MaintenanceInterventionTemplate",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="moved_administrative_deadlines",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["due_date", "asset__name", "title", "id"]
        verbose_name = "Scadenza asset"
        verbose_name_plural = "Scadenze asset"

    def __str__(self) -> str:
        return f"{self.title} - {self.asset.asset_tag} ({self.due_date:%d-%m-%Y})"

    def save(self, *args, **kwargs):
        # Riattivare una scadenza spostata nei piani la riporta nel registro: il
        # collegamento al piano si toglie (prima avrebbe violato il vincolo).
        if self.is_active and self.moved_to_plan_id:
            self.moved_to_plan = None
            update_fields = kwargs.get("update_fields")
            if update_fields is not None and "moved_to_plan" not in update_fields:
                kwargs["update_fields"] = [*update_fields, "moved_to_plan"]
        super().save(*args, **kwargs)

    def clean(self):
        self.title = (self.title or "").strip()
        self.reference_code = (self.reference_code or "").strip()
        self.issuer = (self.issuer or "").strip()
        if not self.title:
            raise ValidationError({"title": "Inserisci un titolo per la scadenza."})
        if self.component_id and self.asset_id and self.component and self.component.asset_id != self.asset_id:
            raise ValidationError({"component": "Il componente selezionato non appartiene all'asset indicato."})

    def days_until_due(self, reference_date=None) -> int | None:
        if not self.due_date:
            return None
        current_day = reference_date or timezone.localdate()
        return (self.due_date - current_day).days

    def next_due_after(self, completed_on):
        """Prossima scadenza dalla periodicita', calcolata dalla scadenza TEORICA; None se non e' periodica.

        Come i piani amministrativi («Dalla scadenza teorica»): una polizza al 31/12
        resta al 31/12 anche se rinnovata il 15/12 o il 10/01. Se l'esecuzione e'
        arrivata con molto ritardo si avanza fino alla prima scadenza non ancora
        superata, senza inventare scadenze intermedie. Prima si contava dalla data di
        esecuzione e la stessa scadenza cambiava data dopo «Sposta nei piani».
        """
        if not self.recurrence_months or not completed_on:
            return None
        base = self.due_date or completed_on
        next_due = _add_months(base, self.recurrence_months)
        guard = 0
        while next_due < completed_on and guard < 500:
            next_due = _add_months(next_due, self.recurrence_months)
            guard += 1
        return next_due

    def series_siblings(self):
        """Altre righe attive della stessa serie (stesso asset, componente e titolo).

        Prima della periodicita' le scadenze ricorrenti si inserivano una riga per data.
        """
        return AssetAdministrativeDeadline.objects.filter(
            asset_id=self.asset_id,
            component_id=self.component_id,
            title__iexact=self.title,
            is_active=True,
        ).exclude(pk=self.pk)


class AssetAdministrativeDeadlineCompletion(models.Model):
    deadline = models.ForeignKey(
        AssetAdministrativeDeadline,
        on_delete=models.CASCADE,
        related_name="completions",
    )
    completed_on = models.DateField(db_index=True)
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="completed_asset_administrative_deadlines",
    )
    cost_eur = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    duration_minutes = models.PositiveIntegerField(default=0)
    notes = models.TextField(blank=True, default="")
    next_due_date = models.DateField(null=True, blank=True)
    # Esecuzione nata da una verifica impianto collegata alla scadenza (es. verifica
    # SAT): resta come traccia anche se la verifica viene poi eliminata.
    periodic_check_session = models.ForeignKey(
        "PeriodicCheckSession",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="deadline_completions",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-completed_on", "-id"]
        verbose_name = "Esecuzione scadenza"
        verbose_name_plural = "Esecuzioni scadenze"

    def __str__(self) -> str:
        return f"Completamento {self.deadline_id} del {self.completed_on:%d-%m-%Y}"


def _admin_deadline_completion_attachment_upload_to(instance, filename: str) -> str:
    asset_tag = "asset-tmp"
    completion = getattr(instance, "completion", None)
    deadline = getattr(completion, "deadline", None) if completion else None
    asset = getattr(deadline, "asset", None) if deadline else None
    if asset is not None:
        asset_tag = asset.asset_tag or f"asset-{asset.id}"
    suffix = Path(filename or "").suffix.lower()[:20]
    stem = slugify(Path(filename or "").stem)[:80] or "allegato"
    stamp = timezone.now().strftime("%Y%m%d_%H%M%S")
    token = uuid.uuid4().hex[:8]
    completion_id = getattr(instance, "completion_id", None) or "tmp"
    return f"assets_admin_deadlines/{asset_tag}/{completion_id}/{stamp}_{token}_{stem}{suffix}"


class AssetAdministrativeDeadlineCompletionAttachment(models.Model):
    completion = models.ForeignKey(
        AssetAdministrativeDeadlineCompletion,
        on_delete=models.CASCADE,
        related_name="attachments",
    )
    file = models.FileField(
        upload_to=_admin_deadline_completion_attachment_upload_to,
        storage=PrivateAssetAdministrativeDeadlineStorage(),
    )
    original_name = models.CharField(max_length=255, blank=True, default="")
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="asset_admin_deadline_completion_attachments_uploaded",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"AdminDeadlineAttachment<{self.completion_id}:{self.original_name or Path(self.file.name).name}>"

    def save(self, *args, **kwargs):
        if not self.original_name and self.file:
            self.original_name = Path(self.file.name).name[:255]
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        storage = self.file.storage if self.file else None
        file_name = self.file.name if self.file else ""
        super().delete(*args, **kwargs)
        if storage and file_name and storage.exists(file_name):
            storage.delete(file_name)


class MaintenanceInterventionTemplate(models.Model):
    """Piano di manutenzione: *cosa* deve essere fatto (+ checklist).

    Nella UI si chiama "Piano di manutenzione". Il nome della classe resta quello
    storico per non toccare le migliaia di riferimenti esistenti; il *dove* e il
    *quando* vivono in :class:`MaintenancePlanAssignment`.
    """

    TYPE_ROUTINE = "ROUTINE"
    TYPE_INSPECTION = "INSPECTION"
    TYPE_LUBRICATION = "LUBRICATION"
    TYPE_CLEANING = "CLEANING"
    TYPE_REPLACEMENT = "REPLACEMENT"
    TYPE_ADJUSTMENT = "ADJUSTMENT"
    TYPE_SAFETY = "SAFETY"
    TYPE_CALIBRATION = "CALIBRATION"
    TYPE_ADMINISTRATIVE = "ADMINISTRATIVE"
    TYPE_OTHER = "OTHER"
    MAINTENANCE_TYPE_CHOICES = [
        (TYPE_ROUTINE, "Manutenzione ordinaria"),
        (TYPE_INSPECTION, "Controllo / ispezione"),
        (TYPE_LUBRICATION, "Lubrificazione"),
        (TYPE_CLEANING, "Pulizia tecnica"),
        (TYPE_REPLACEMENT, "Sostituzione programmata"),
        (TYPE_ADJUSTMENT, "Regolazione / taratura meccanica"),
        (TYPE_SAFETY, "Sicurezza"),
        (TYPE_CALIBRATION, "Taratura strumento"),
        (TYPE_ADMINISTRATIVE, "Scadenza amministrativa"),
        (TYPE_OTHER, "Altro"),
    ]

    MODE_INTERNAL = "INTERNAL"
    MODE_EXTERNAL = "EXTERNAL"
    EXECUTION_MODE_CHOICES = [
        (MODE_INTERNAL, "Interna"),
        (MODE_EXTERNAL, "Esterna (ditta terza)"),
    ]

    code = models.SlugField(max_length=80, unique=True)
    label = models.CharField(max_length=120)
    maintenance_type = models.CharField(
        max_length=24,
        choices=MAINTENANCE_TYPE_CHOICES,
        default=TYPE_ROUTINE,
        db_index=True,
    )
    description = models.TextField(blank=True, default="")
    estimated_duration_minutes = models.PositiveIntegerField(
        default=0,
        help_text="Durata indicativa usata per pianificare il carico di lavoro.",
    )
    required_materials = models.TextField(
        blank=True,
        default="",
        help_text="Ricambi, consumabili o attrezzature normalmente necessari.",
    )
    asset_category = models.ForeignKey(
        AssetCategory,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="maintenance_intervention_templates",
        help_text="Categoria di riferimento (facoltativa). Il perimetro reale lo danno le assegnazioni.",
    )
    execution_mode = models.CharField(
        max_length=20,
        choices=EXECUTION_MODE_CHOICES,
        default=MODE_INTERNAL,
        db_index=True,
        help_text="Modalita' predefinita di esecuzione; ogni assegnazione puo' sovrascriverla.",
    )
    default_supplier = models.ForeignKey(
        "anagrafica.Fornitore",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="default_maintenance_plans",
        help_text="Ditta esterna predefinita (solo per piani eseguiti all'esterno).",
    )
    default_assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="default_maintenance_plans",
        help_text="Manutentore interno predefinito.",
    )
    attachment_required = models.BooleanField(
        default=False,
        db_index=True,
        help_text="Se attivo, la manutenzione non si puo' chiudere senza allegato (obbligatorio per le amministrative).",
    )
    schedule_anchor = models.CharField(
        max_length=20,
        choices=[
            ("FROM_COMPLETION", "Dalla data di esecuzione"),
            ("FIXED_CALENDAR", "Dalla scadenza teorica"),
        ],
        blank=True,
        default="",
        help_text=(
            "Vuoto = default per tipo: ordinaria dalla data di esecuzione, "
            "amministrativa dalla scadenza teorica (il ritardo non sposta il calendario)."
        ),
    )
    sort_order = models.IntegerField(default=100)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "label", "id"]
        verbose_name = "Piano di manutenzione"
        verbose_name_plural = "Piani di manutenzione"

    def __str__(self) -> str:
        if self.asset_category_id and self.asset_category:
            return f"{self.asset_category.label} - {self.label}"
        return self.label

    def clean(self):
        self.label = (self.label or "").strip()
        self.description = (self.description or "").strip()
        self.required_materials = (self.required_materials or "").strip()
        if not self.label:
            raise ValidationError({"label": "Inserisci il nome del piano di manutenzione."})
        if self.execution_mode == self.MODE_INTERNAL:
            # Un piano interno non ha ditta terza predefinita.
            self.default_supplier = None
        if self.is_administrative:
            # Regola non negoziabile: la scadenza amministrativa si chiude col documento.
            self.attachment_required = True

    @property
    def is_administrative(self) -> bool:
        return self.maintenance_type == self.TYPE_ADMINISTRATIVE

    @property
    def is_external(self) -> bool:
        return self.execution_mode == self.MODE_EXTERNAL

    @property
    def default_schedule_anchor(self) -> str:
        """Ancoraggio effettivo della periodicita'.

        Un'amministrativa eseguita in ritardo NON deve spostare in avanti tutto il
        calendario futuro: la prossima scadenza si conta dalla scadenza teorica.
        """
        if self.schedule_anchor:
            return self.schedule_anchor
        return "FIXED_CALENDAR" if self.is_administrative else "FROM_COMPLETION"

    @property
    def workorder_kind(self) -> str:
        if self.maintenance_type == self.TYPE_SAFETY:
            return "SAFETY"
        if self.maintenance_type == self.TYPE_CALIBRATION:
            return "CALIBRATION"
        return "PREVENTIVE"


class MaintenanceChecklistStep(models.Model):
    """Step di checklist predefiniti collegati a un template intervento.
    Vengono copiati automaticamente come WorkOrderChecklist alla creazione dell'OdL."""

    intervention_template = models.ForeignKey(
        MaintenanceInterventionTemplate,
        on_delete=models.CASCADE,
        related_name="checklist_steps",
    )
    step_number = models.PositiveSmallIntegerField(default=10)
    description = models.CharField(max_length=255)
    step_type = models.CharField(
        max_length=10,
        choices=[
            ("YES_NO", "Sì/No"),
            ("MEASURE", "Misura"),
            ("TEXT", "Testo"),
            ("PHOTO", "Foto"),
        ],
        default="YES_NO",
    )
    is_mandatory = models.BooleanField(
        default=False,
        help_text="Step obbligatorio/di sicurezza: blocca la chiusura dell'OdL finché non è completo o saltato con motivazione.",
    )
    unit = models.CharField(max_length=20, blank=True, default="", help_text="Unità di misura (solo step Misura).")
    range_min = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    range_max = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    class Meta:
        ordering = ["intervention_template", "step_number", "id"]
        verbose_name = "Step checklist template"
        verbose_name_plural = "Step checklist template"

    def __str__(self) -> str:
        return f"{self.intervention_template.label} - step {self.step_number}: {self.description}"


class MaintenanceRule(models.Model):
    THRESHOLD_DAYS = "DAYS"
    THRESHOLD_HOURS = "HOURS"
    THRESHOLD_KM = "KM"
    THRESHOLD_CYCLES = "CYCLES"
    THRESHOLD_TYPE_CHOICES = [
        (THRESHOLD_DAYS, "Giorni"),
        (THRESHOLD_HOURS, "Ore"),
        (THRESHOLD_KM, "Km"),
        (THRESHOLD_CYCLES, "Cicli"),
    ]

    MODE_INTERNAL = "INTERNAL"
    MODE_EXTERNAL = "EXTERNAL"
    EXECUTION_MODE_CHOICES = [
        (MODE_INTERNAL, "Interna"),
        (MODE_EXTERNAL, "Esterna (ditta terza)"),
    ]

    SCOPE_CATEGORY = "CATEGORY"
    SCOPE_ASSETS = "ASSETS"
    SCOPE_CHOICES = [
        (SCOPE_CATEGORY, "Tutti gli asset della categoria"),
        (SCOPE_ASSETS, "Solo asset selezionati"),
    ]

    intervention_template = models.ForeignKey(
        "MaintenanceInterventionTemplate",
        on_delete=models.PROTECT,
        related_name="maintenance_rules",
    )
    asset_category = models.ForeignKey(
        AssetCategory,
        on_delete=models.CASCADE,
        related_name="maintenance_rules",
    )
    scope_type = models.CharField(
        max_length=16,
        choices=SCOPE_CHOICES,
        default=SCOPE_CATEGORY,
        db_index=True,
    )
    assets = models.ManyToManyField(
        Asset,
        blank=True,
        related_name="maintenance_plans",
        help_text="Usati solo quando l'ambito del piano e 'Solo asset selezionati'.",
    )
    # In Step 2 i threshold a ore/km/cicli sono modellati ma non ancora pienamente operativi.
    threshold_type = models.CharField(max_length=20, choices=THRESHOLD_TYPE_CHOICES, default=THRESHOLD_DAYS, db_index=True)
    threshold_value = models.PositiveIntegerField()
    warning_days = models.PositiveIntegerField(default=15)
    # Interna (fatta dal team) o esterna (ditta terza). Il fornitore è opzionale:
    # una manutenzione può essere "esterna" anche prima di sapere quale ditta la esegue.
    execution_mode = models.CharField(
        max_length=20,
        choices=EXECUTION_MODE_CHOICES,
        default=MODE_INTERNAL,
        db_index=True,
    )
    supplier = models.ForeignKey(
        "anagrafica.Fornitore",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="maintenance_rules",
        help_text="Ditta esterna che esegue l'intervento (solo per manutenzioni esterne).",
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_maintenance_plans",
        help_text="Manutentore interno predefinito per gli OdL generati dal piano.",
    )
    first_due_date = models.DateField(
        null=True,
        blank=True,
        db_index=True,
        help_text="Prima scadenza del piano quando non esistono ancora esecuzioni.",
    )
    auto_generate_workorders = models.BooleanField(
        default=True,
        db_index=True,
        help_text="Genera automaticamente l'OdL quando il piano entra nella finestra di preavviso.",
    )
    legacy_periodic_verifications = models.ManyToManyField(
        "PeriodicVerification",
        blank=True,
        related_name="maintenance_rules",
    )
    sort_order = models.IntegerField(default=100)
    is_active = models.BooleanField(default=True, db_index=True)
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["asset_category__sort_order", "asset_category__label", "sort_order", "id"]
        verbose_name = "Regola manutenzione"
        verbose_name_plural = "Regole manutenzione"

    @property
    def is_external(self) -> bool:
        return self.execution_mode == self.MODE_EXTERNAL

    def __str__(self) -> str:
        return (
            f"{self.asset_category.label} - {self.intervention_template.label} "
            f"({self.threshold_value} {self.get_threshold_type_display()})"
        )

    def clean(self):
        self.notes = (self.notes or "").strip()
        # Coerenza interna/esterna: una manutenzione interna non ha ditta terza.
        if self.execution_mode == self.MODE_INTERNAL:
            self.supplier = None
        if not self.asset_category_id:
            raise ValidationError({"asset_category": "Seleziona una categoria asset."})
        if not self.intervention_template_id:
            raise ValidationError({"intervention_template": "Seleziona un template intervento."})
        template_category_id = getattr(self.intervention_template, "asset_category_id", None)
        if template_category_id and template_category_id != self.asset_category_id:
            raise ValidationError(
                {
                    "intervention_template": (
                        "Il template selezionato e legato a una categoria diversa rispetto alla regola."
                    )
                }
        )

    def applies_to_asset(self, asset: Asset | None) -> bool:
        if asset is None or asset.asset_category_id != self.asset_category_id:
            return False
        if self.scope_type == self.SCOPE_ASSETS:
            return self.assets.filter(pk=asset.pk).exists()
        return True


class MaintenanceRuleAssetOverride(models.Model):
    asset = models.ForeignKey(
        Asset,
        on_delete=models.CASCADE,
        related_name="maintenance_rule_overrides",
    )
    base_rule = models.ForeignKey(
        "MaintenanceRule",
        on_delete=models.CASCADE,
        related_name="asset_overrides",
    )
    override_threshold_type = models.CharField(
        max_length=20,
        choices=MaintenanceRule.THRESHOLD_TYPE_CHOICES,
        null=True,
        blank=True,
        db_index=True,
    )
    override_threshold_value = models.PositiveIntegerField(null=True, blank=True)
    override_intervention_template = models.ForeignKey(
        "MaintenanceInterventionTemplate",
        on_delete=models.PROTECT,
        related_name="asset_rule_overrides",
        null=True,
        blank=True,
    )
    is_disabled = models.BooleanField(default=False, db_index=True)
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["asset__name", "asset__asset_tag", "base_rule__sort_order", "id"]
        verbose_name = "Override regola manutenzione asset"
        verbose_name_plural = "Override regole manutenzione asset"
        constraints = [
            models.UniqueConstraint(
                fields=["asset", "base_rule"],
                name="uniq_maintenance_rule_asset_override",
            )
        ]

    def __str__(self) -> str:
        asset_label = getattr(self.asset, "asset_tag", self.asset_id)
        rule_label = getattr(getattr(self.base_rule, "intervention_template", None), "label", self.base_rule_id)
        return f"{asset_label} - {rule_label}"

    @property
    def has_effective_override(self) -> bool:
        return bool(
            self.is_disabled
            or self.override_threshold_type
            or self.override_threshold_value is not None
            or self.override_intervention_template_id
            or (self.notes or "").strip()
        )

    @property
    def is_redundant(self) -> bool:
        return not self.has_effective_override

    def clean(self):
        self.notes = (self.notes or "").strip()
        if not self.asset_id:
            raise ValidationError({"asset": "Seleziona un asset."})
        if not self.base_rule_id:
            raise ValidationError({"base_rule": "Seleziona una regola base."})

        asset_category_id = getattr(self.asset, "asset_category_id", None)
        base_rule_category_id = getattr(self.base_rule, "asset_category_id", None)
        if not asset_category_id:
            raise ValidationError(
                {"asset": "L'asset selezionato non ha una categoria compatibile con le regole standard."}
            )
        if asset_category_id != base_rule_category_id:
            raise ValidationError(
                {"base_rule": "La regola base non appartiene alla stessa categoria dell'asset selezionato."}
            )

        if self.override_threshold_type and self.override_threshold_value is None:
            raise ValidationError(
                {
                    "override_threshold_value": (
                        "Quando cambi il tipo soglia devi indicare anche il valore soglia dell'override."
                    )
                }
            )

        override_template_category_id = getattr(self.override_intervention_template, "asset_category_id", None)
        if override_template_category_id and override_template_category_id != base_rule_category_id:
            raise ValidationError(
                {
                    "override_intervention_template": (
                        "Il template override deve essere generale oppure della stessa categoria della regola base."
                    )
                }
            )


class AssistanceContract(models.Model):
    TYPE_FULL_SERVICE = "FULL_SERVICE"
    TYPE_ON_CALL = "ON_CALL"
    TYPE_WARRANTY = "WARRANTY"
    TYPE_RENTAL = "RENTAL"
    TYPE_OTHER = "OTHER"
    TYPE_CHOICES = [
        (TYPE_FULL_SERVICE, "Full service"),
        (TYPE_ON_CALL, "A chiamata"),
        (TYPE_WARRANTY, "Garanzia"),
        (TYPE_RENTAL, "Noleggio / service"),
        (TYPE_OTHER, "Altro"),
    ]

    supplier = models.ForeignKey(
        "anagrafica.Fornitore",
        on_delete=models.CASCADE,
        related_name="assistance_contracts",
    )
    asset = models.ForeignKey(
        Asset,
        on_delete=models.CASCADE,
        related_name="assistance_contracts",
        null=True,
        blank=True,
    )
    asset_category = models.ForeignKey(
        AssetCategory,
        on_delete=models.CASCADE,
        related_name="assistance_contracts",
        null=True,
        blank=True,
    )
    document = models.ForeignKey(
        "anagrafica.FornitoreDocumento",
        on_delete=models.SET_NULL,
        related_name="assistance_contracts",
        null=True,
        blank=True,
    )
    code = models.CharField(max_length=80, blank=True, default="")
    title = models.CharField(max_length=200)
    contract_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default=TYPE_OTHER, db_index=True)
    start_date = models.DateField(default=timezone.localdate, db_index=True)
    end_date = models.DateField(null=True, blank=True, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)
    sla_description = models.CharField(max_length=255, blank=True, default="")
    coverage_summary = models.TextField(blank=True, default="")
    periodic_cost_eur = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        default=None,
    )
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_active", "end_date", "supplier__ragione_sociale", "title", "id"]
        verbose_name = "Contratto assistenza"
        verbose_name_plural = "Contratti assistenza"

    def __str__(self) -> str:
        label = self.code or self.title
        return f"{self.supplier} - {label}"

    @property
    def target_label(self) -> str:
        if self.asset_id and self.asset:
            return f"Asset {self.asset.asset_tag}"
        if self.asset_category_id and self.asset_category:
            return f"Categoria {self.asset_category.label}"
        return "Generale"

    def is_current(self, reference_date=None) -> bool:
        current_day = reference_date or timezone.localdate()
        if not self.is_active:
            return False
        if self.start_date and self.start_date > current_day:
            return False
        if self.end_date and self.end_date < current_day:
            return False
        return True

    def applies_to_asset(self, asset: Asset | None) -> bool:
        if asset is None:
            return False
        if self.asset_id:
            return self.asset_id == asset.id
        if self.asset_category_id:
            return self.asset_category_id == getattr(asset, "asset_category_id", None)
        return True

    def clean(self):
        self.code = (self.code or "").strip()
        self.title = (self.title or "").strip()
        self.sla_description = (self.sla_description or "").strip()
        self.coverage_summary = (self.coverage_summary or "").strip()
        self.notes = (self.notes or "").strip()
        if not self.title:
            raise ValidationError({"title": "Inserisci un titolo contratto."})
        if self.asset_id and self.asset_category_id:
            raise ValidationError(
                {"asset_category": "Scegli un contratto generale, per categoria oppure per singolo asset, non entrambi."}
            )
        if self.end_date and self.start_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "La data fine non puo essere precedente alla data inizio."})
        if self.document_id and getattr(self.document, "fornitore_id", None) != self.supplier_id:
            raise ValidationError({"document": "Il documento selezionato appartiene a un fornitore diverso."})


class SoftwareLicense(models.Model):
    CATEGORY_SOFTWARE = "SOFTWARE"
    CATEGORY_ANTIVIRUS = "ANTIVIRUS"
    CATEGORY_OFFICE = "OFFICE"
    CATEGORY_CHOICES = [
        (CATEGORY_SOFTWARE, "Software"),
        (CATEGORY_ANTIVIRUS, "Antivirus"),
        (CATEGORY_OFFICE, "Office"),
    ]

    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default=CATEGORY_SOFTWARE, db_index=True)
    vendor = models.CharField(max_length=120, blank=True, default="")
    product_name = models.CharField(max_length=200)
    edition = models.CharField(max_length=120, blank=True, default="")
    license_reference = models.CharField(max_length=120, blank=True, default="")
    account_email = models.CharField(max_length=200, blank=True, default="")
    asset = models.ForeignKey(
        Asset,
        on_delete=models.SET_NULL,
        related_name="software_licenses",
        null=True,
        blank=True,
    )
    assigned_anagrafica_id = models.IntegerField(null=True, blank=True, db_index=True)
    assigned_legacy_user_id = models.IntegerField(null=True, blank=True, db_index=True)
    assigned_to_display = models.CharField(max_length=200, blank=True, default="")
    assigned_reparto = models.CharField(max_length=120, blank=True, default="")
    seats_total = models.PositiveIntegerField(null=True, blank=True)
    seats_used = models.PositiveIntegerField(default=1)
    purchase_date = models.DateField(null=True, blank=True)
    renewal_date = models.DateField(null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)
    auto_renew = models.BooleanField(default=False)
    # Software dell'inventario (vendor|prodotto normalizzati, come in security.SoftwareInstallation):
    # con il collegamento i PC che hanno il software installato si contano da soli.
    inventory_key = models.CharField(max_length=300, blank=True, default="", db_index=True)
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["category", "vendor", "product_name", "id"]
        verbose_name = "Licenza software"
        verbose_name_plural = "Licenze software"

    def __str__(self) -> str:
        label = " - ".join(part for part in [self.product_name, self.edition] if part)
        return label or self.license_reference or f"Licenza #{self.pk or 'new'}"

    @property
    def assignment_scope(self) -> str:
        if self.asset_id:
            return "asset"
        if self.assigned_anagrafica_id or self.assigned_legacy_user_id:
            return "user"
        return "unassigned"

    @property
    def assignment_label(self) -> str:
        if self.asset_id and self.asset:
            return f"{self.asset.asset_tag} - {self.asset.name}"
        return self.assigned_to_display or "Da assegnare"

    def clean(self):
        self.vendor = (self.vendor or "").strip()
        self.product_name = (self.product_name or "").strip()
        self.edition = (self.edition or "").strip()
        self.license_reference = (self.license_reference or "").strip()
        self.account_email = (self.account_email or "").strip()
        self.assigned_to_display = (self.assigned_to_display or "").strip()
        self.assigned_reparto = (self.assigned_reparto or "").strip()
        self.notes = (self.notes or "").strip()

        if not self.product_name:
            raise ValidationError({"product_name": "Inserisci il nome del prodotto o della licenza."})
        if self.asset_id and (self.assigned_anagrafica_id or self.assigned_legacy_user_id):
            raise ValidationError(
                {"assigned_to_display": "Assegna la licenza a un asset oppure a un dipendente, non entrambi."}
            )
        if (
            self.assigned_legacy_user_id
            and self.assigned_anagrafica_id is None
            and not self.assigned_to_display
        ):
            raise ValidationError({"assigned_to_display": "Completa il nominativo del dipendente assegnatario."})
        if self.seats_total is not None and self.seats_used > self.seats_total:
            raise ValidationError({"seats_used": "I posti utilizzati non possono superare i posti acquistati."})
        if self.expiry_date and self.renewal_date and self.renewal_date > self.expiry_date:
            raise ValidationError({"renewal_date": "Il rinnovo non puo essere successivo alla scadenza attuale."})


class SoftwareLicenseRenewal(models.Model):
    """Un rinnovo di una licenza: lo storico non si sovrascrive quando cambia la scadenza."""

    license = models.ForeignKey(SoftwareLicense, on_delete=models.CASCADE, related_name="renewals")
    renewed_on = models.DateField(default=timezone.localdate)
    period_start = models.DateField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)
    previous_expiry = models.DateField(null=True, blank=True)
    seats_total = models.PositiveIntegerField(null=True, blank=True)
    cost_eur = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    supplier = models.ForeignKey("anagrafica.Fornitore", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    reference = models.CharField(max_length=200, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-renewed_on", "-id"]
        verbose_name = "Rinnovo licenza software"
        verbose_name_plural = "Rinnovi licenze software"

    def __str__(self) -> str:
        return f"{self.license} · rinnovo {self.renewed_on:%d/%m/%Y}"


class SoftwareCatalogEntry(models.Model):
    """Decisioni dell'azienda su un prodotto dell'inventario: classificazione, licenza, versione minima."""

    CLASS_UNREVIEWED = "da_classificare"
    CLASS_ALLOWED = "consentito"
    CLASS_REMOVE = "da_rimuovere"
    CLASS_FORBIDDEN = "non_autorizzato"
    CLASSIFICATION_CHOICES = [
        (CLASS_UNREVIEWED, "Da classificare"),
        (CLASS_ALLOWED, "Consentito"),
        (CLASS_REMOVE, "Da rimuovere"),
        (CLASS_FORBIDDEN, "Non autorizzato"),
    ]
    LICENSING_UNKNOWN = "da_verificare"
    LICENSING_FREE = "gratuito"
    LICENSING_PAID = "a_pagamento"
    LICENSING_CHOICES = [
        (LICENSING_UNKNOWN, "Da verificare"),
        (LICENSING_FREE, "Gratuito"),
        (LICENSING_PAID, "A pagamento"),
    ]

    inventory_key = models.CharField(max_length=300, unique=True)
    display_name = models.CharField(max_length=255, blank=True, default="")
    vendor_name = models.CharField(max_length=255, blank=True, default="")
    classification = models.CharField(max_length=20, choices=CLASSIFICATION_CHOICES, default=CLASS_UNREVIEWED, db_index=True)
    licensing = models.CharField(max_length=20, choices=LICENSING_CHOICES, default=LICENSING_UNKNOWN)
    min_version = models.CharField(max_length=120, blank=True, default="")
    # Chi applica gli aggiornamenti di questo programma (rivenditore o assistenza): la ditta delle CVE.
    fornitore_patch = models.ForeignKey(
        "anagrafica.Fornitore", on_delete=models.SET_NULL, null=True, blank=True, related_name="software_seguiti",
    )
    notes = models.TextField(blank=True, default="")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["display_name", "inventory_key"]
        verbose_name = "Software a catalogo"
        verbose_name_plural = "Catalogo software"

    def __str__(self) -> str:
        return self.display_name or self.inventory_key


class AssetSenzaInventario(models.Model):
    """Perché un PC o un server non ha l'inventario software: non è un buco da sistemare, lo si è deciso."""

    MOTIVO_DISMESSO = "dismesso"
    MOTIVO_FUORI_DOMINIO = "fuori_dominio"
    MOTIVO_NON_GESTITO = "non_gestito"
    MOTIVO_SPENTO = "spento"
    MOTIVO_ALTRO = "altro"
    MOTIVO_CHOICES = [
        (MOTIVO_DISMESSO, "Dismesso"),
        (MOTIVO_FUORI_DOMINIO, "Fuori dominio"),
        (MOTIVO_NON_GESTITO, "Macchina senza agente (CNC, strumento)"),
        (MOTIVO_SPENTO, "Spento o di scorta"),
        (MOTIVO_ALTRO, "Altro"),
    ]

    asset = models.OneToOneField(Asset, on_delete=models.CASCADE, related_name="senza_inventario")
    motivo = models.CharField(max_length=20, choices=MOTIVO_CHOICES)
    nota = models.CharField(max_length=255, blank=True, default="")
    creato_da = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    creato_il = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Asset senza inventario software"
        verbose_name_plural = "Asset senza inventario software"

    def __str__(self) -> str:
        return f"{self.asset} · {self.get_motivo_display()}"


class SoftwareProduttoreConsentito(models.Model):
    """«Di questo produttore è tutto consentito»: vale anche per i programmi nuovi.

    Solo «consentito»: una regola non può vietare, perché vietare fa scattare gli alert del SOC e va deciso
    programma per programma. Una decisione sul singolo programma vince sempre sulla regola.
    """

    produttore = models.CharField(max_length=120, unique=True)  # prima parola del produttore, minuscola
    etichetta = models.CharField(max_length=255, blank=True, default="")
    creato_da = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    creato_il = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["produttore"]
        verbose_name = "Produttore di software consentito"
        verbose_name_plural = "Produttori di software consentiti"

    def __str__(self) -> str:
        return self.etichetta or self.produttore


class SoftwareDotazioneAttesa(models.Model):
    """«Questi PC devono avere questo programma»: la dotazione attesa, da confrontare con l'inventario.

    ``programma`` è la chiave canonica del Catalogo software (``vendor|product``): vale per tutti i nomi e le
    release dello stesso programma. L'ambito è il tipo di asset (PC e notebook, server, tutti) con un reparto
    opzionale. I PC senza inventario non contano: non si sa cosa hanno (stanno in «PC e server senza inventario»).
    """

    AMBITO_PC = "pc"
    AMBITO_SERVER = "server"
    AMBITO_TUTTI = "tutti"
    AMBITO_CHOICES = [(AMBITO_PC, "PC e notebook"), (AMBITO_SERVER, "Server"), (AMBITO_TUTTI, "PC, notebook e server")]
    TIPI_PER_AMBITO = {
        AMBITO_PC: (Asset.TYPE_PC, Asset.TYPE_NOTEBOOK),
        AMBITO_SERVER: (Asset.TYPE_SERVER,),
        AMBITO_TUTTI: (Asset.TYPE_PC, Asset.TYPE_NOTEBOOK, Asset.TYPE_SERVER),
    }

    programma = models.CharField(max_length=300)
    etichetta = models.CharField(max_length=255, blank=True, default="")
    ambito = models.CharField(max_length=10, choices=AMBITO_CHOICES, default=AMBITO_PC)
    reparto = models.CharField(max_length=120, blank=True, default="", help_text="Vuoto = tutti i reparti.")
    nota = models.CharField(max_length=255, blank=True, default="")
    creato_da = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    creato_il = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["etichetta", "programma", "ambito", "reparto"]
        constraints = [models.UniqueConstraint(fields=["programma", "ambito", "reparto"], name="uniq_software_dotazione_attesa")]
        verbose_name = "Dotazione software attesa"
        verbose_name_plural = "Dotazioni software attese"

    def __str__(self) -> str:
        dove = self.get_ambito_display() + (f" del reparto {self.reparto}" if self.reparto else "")
        return f"{self.etichetta or self.programma} su {dove}"

    @property
    def tipi(self):
        return self.TIPI_PER_AMBITO.get(self.ambito, self.TIPI_PER_AMBITO[self.AMBITO_PC])


class WorkMachine(models.Model):
    asset = models.OneToOneField(Asset, on_delete=models.CASCADE, related_name="work_machine")
    source_key = models.CharField(max_length=64, unique=True, db_index=True)
    x_mm = models.PositiveIntegerField(null=True, blank=True)
    y_mm = models.PositiveIntegerField(null=True, blank=True)
    z_mm = models.PositiveIntegerField(null=True, blank=True)
    diameter_mm = models.PositiveIntegerField(null=True, blank=True)
    spindle_mm = models.PositiveIntegerField(null=True, blank=True)
    year = models.PositiveIntegerField(null=True, blank=True)
    tmc = models.PositiveIntegerField(null=True, blank=True)
    tcr_enabled = models.BooleanField(default=False)
    pressure_bar = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    cnc_controlled = models.BooleanField(default=False)
    five_axes = models.BooleanField(default=False)
    accuracy_from = models.CharField(max_length=120, blank=True, default="")
    next_maintenance_date = models.DateField(null=True, blank=True, db_index=True)
    maintenance_reminder_days = models.PositiveIntegerField(default=30)
    photo = models.ImageField(upload_to="assets/work_machines/photos/", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["asset__name", "asset__asset_tag", "asset_id"]

    def __str__(self) -> str:
        return f"WorkMachine<{self.asset.asset_tag}>"


def _add_months(base_date, months: int):
    safe_months = max(0, int(months or 0))
    month_index = (base_date.month - 1) + safe_months
    year = base_date.year + (month_index // 12)
    month = (month_index % 12) + 1
    day = min(base_date.day, calendar.monthrange(year, month)[1])
    return base_date.replace(year=year, month=month, day=day)


class PeriodicVerification(models.Model):
    name = models.CharField(max_length=200)
    supplier = models.ForeignKey(
        "anagrafica.Fornitore",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="periodic_verifications",
    )
    frequency_months = models.PositiveIntegerField(default=12)
    last_verification_date = models.DateField(null=True, blank=True)
    next_verification_date = models.DateField(null=True, blank=True, db_index=True)
    assets = models.ManyToManyField(Asset, related_name="periodic_verifications", blank=True)
    notes = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True, db_index=True)
    # Deprecation marker: True = gestita via MaintenanceRule/generate_scheduled_workorders
    is_legacy = models.BooleanField(
        default=False,
        db_index=True,
        help_text=(
            "Se True, il trigger temporale è gestito da MaintenanceRule. "
            "Questo record rimane come riferimento fornitore/contratto."
        ),
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_periodic_verifications",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "id"]
        verbose_name = "Manutenzione periodica"
        verbose_name_plural = "Manutenzioni periodiche"

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs):
        if self.last_verification_date and not self.next_verification_date:
            self.next_verification_date = _add_months(self.last_verification_date, self.frequency_months)
        super().save(*args, **kwargs)


def _plant_layout_image_upload_to(instance, filename: str) -> str:
    suffix = Path(filename or "").suffix.lower()[:10]
    stem = slugify(Path(filename or "").stem)[:80] or "planimetria"
    token = uuid.uuid4().hex[:8]
    return f"assets_layouts/{token}_{stem}{suffix}"


class PlantLayout(models.Model):
    DEFAULT_CATEGORY = "Officina"

    category = models.CharField(max_length=80, default=DEFAULT_CATEGORY, db_index=True)
    name = models.CharField(max_length=120)
    description = models.CharField(max_length=255, blank=True, default="")
    image = models.ImageField(upload_to=_plant_layout_image_upload_to, storage=PlanimetrieStorage())
    is_active = models.BooleanField(default=False, db_index=True)
    # Pianta base + livelli: un servizio (condizionatori, differenziali...) disegnato sullo
    # stesso edificio è un livello della pianta base, allineato con due punti.
    base = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="livelli",
        verbose_name="Pianta base",
    )
    # {"matrice": [a, b, c, d, e, f], "punti": [[x, y, xb, yb], ...], "base_immagine": "...", "da_verificare": bool}
    # x_base = a*x + b*y + c ; y_base = d*x + e*y + f (tutto in % delle immagini)
    allineamento = models.JSONField(default=dict, blank=True)
    colore = models.CharField(max_length=7, blank=True, default="")
    asset_categories = models.ManyToManyField(
        "AssetCategory", blank=True, related_name="plant_layouts", verbose_name="Categorie su questa planimetria",
    )
    # {"punti": [[x1, y1], [x2, y2]], "metri": 12.5, "rapporto": altezza/larghezza dell'immagine}
    scala = models.JSONField(default=dict, blank=True)
    # «Importa planimetrie»: il PDF da cui è nata la pianta (la lettura degli asset lo rilegge)
    # e lo stato: {"file", "il", "da", "punteggio", "validata", "validata_il", "validata_da"}
    sorgente_pdf = models.FileField(upload_to="planimetrie_sorgenti/", storage=PlanimetrieStorage(), max_length=200, blank=True, default="")
    importazione = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["category", "-is_active", "name", "id"]

    def __str__(self) -> str:
        return f"{self.category} - {self.name}"

    # --- livelli -----------------------------------------------------------
    @property
    def matrice(self) -> list[float] | None:
        m = (self.allineamento or {}).get("matrice")
        if isinstance(m, list) and len(m) == 6:
            try:
                return [float(v) for v in m]
            except (TypeError, ValueError):
                return None
        return None

    @property
    def e_livello(self) -> bool:
        return bool(self.base_id)

    @property
    def allineato(self) -> bool:
        return bool(self.base_id and self.matrice)

    def su_base(self, x, y) -> tuple[float, float] | None:
        """Punto di questo livello (in %) sulla pianta base (in %)."""
        m = self.matrice
        if not m:
            return None
        x, y = float(x), float(y)
        return round(m[0] * x + m[1] * y + m[2], 2), round(m[3] * x + m[4] * y + m[5], 2)

    # --- scala reale ---------------------------------------------------------
    @property
    def ha_scala(self) -> bool:
        s = self.scala or {}
        return bool(s.get("punti") and s.get("metri") and s.get("rapporto"))

    def _unita(self, x1, y1, x2, y2) -> float:
        rapporto = float((self.scala or {}).get("rapporto") or 1)
        return math.hypot(float(x2) - float(x1), (float(y2) - float(y1)) * rapporto)

    def metri_tra(self, x1, y1, x2, y2) -> float | None:
        """Distanza reale fra due punti (in %) secondo la quota tarata."""
        if not self.ha_scala:
            return None
        (a, b), (c, d) = self.scala["punti"][:2]
        rif = self._unita(a, b, c, d)
        if rif <= 0:
            return None
        return self._unita(x1, y1, x2, y2) / rif * float(self.scala["metri"])

    def metri_quadri(self, superficie_percentuale: float) -> float | None:
        """Superficie reale di un'area espressa in «% × %» della pianta."""
        if not self.ha_scala:
            return None
        (a, b), (c, d) = self.scala["punti"][:2]
        rif = self._unita(a, b, c, d)
        if rif <= 0:
            return None
        metri_per_unita = float(self.scala["metri"]) / rif  # unità = 1% della larghezza
        rapporto = float(self.scala.get("rapporto") or 1)
        return float(superficie_percentuale) * rapporto * metri_per_unita ** 2

    def save(self, *args, **kwargs):
        previous_name = ""
        previous_storage = None
        self.category = (str(self.category or "").strip() or self.DEFAULT_CATEGORY)[:80]
        if self.pk:
            previous = PlantLayout.objects.filter(pk=self.pk).only("image").first()
            if previous and previous.image and previous.image.name != getattr(self.image, "name", ""):
                previous_name = previous.image.name
                previous_storage = previous.image.storage
        super().save(*args, **kwargs)
        if self.is_active:
            vecchie = list(
                PlantLayout.objects.exclude(pk=self.pk).filter(is_active=True, category__iexact=self.category)
            )
            PlantLayout.objects.exclude(pk=self.pk).filter(is_active=True, category__iexact=self.category).update(is_active=False)
            # i livelli della versione precedente passano a questa: l'allineamento resta, ma va controllato
            for livello in PlantLayout.objects.filter(base__in=vecchie).exclude(pk=self.pk):
                livello.base = self
                dati = dict(livello.allineamento or {})
                if dati.get("matrice"):
                    dati["da_verificare"] = dati.get("base_immagine") != (self.image.name if self.image else "")
                livello.allineamento = dati
                livello.save(update_fields=["base", "allineamento", "updated_at"])
        if previous_storage and previous_name and previous_storage.exists(previous_name):
            previous_storage.delete(previous_name)

    def delete(self, *args, **kwargs):
        storage = self.image.storage if self.image else None
        file_name = self.image.name if self.image else ""
        sorgente = self.sorgente_pdf.name if self.sorgente_pdf else ""
        sorgente_storage = self.sorgente_pdf.storage if self.sorgente_pdf else None
        super().delete(*args, **kwargs)
        if storage and file_name and storage.exists(file_name):
            storage.delete(file_name)
        if sorgente_storage and sorgente and sorgente_storage.exists(sorgente):
            sorgente_storage.delete(sorgente)


class PlantLayoutArea(models.Model):
    layout = models.ForeignKey(PlantLayout, on_delete=models.CASCADE, related_name="areas")
    name = models.CharField(max_length=120)
    reparto_code = models.CharField(max_length=120, blank=True, default="", db_index=True)
    color = models.CharField(max_length=7, default="#2563EB")
    notes = models.CharField(max_length=255, blank=True, default="")
    x_percent = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    y_percent = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    width_percent = models.DecimalField(max_digits=6, decimal_places=2, default=10)
    height_percent = models.DecimalField(max_digits=6, decimal_places=2, default=10)
    # Forma libera (reparto a «L» o irregolare): vertici [[x, y], ...] in % della pianta.
    # Vuoto = rettangolo. Con i punti, x/y/larghezza/altezza restano il riquadro che li
    # contiene, così chi legge solo il rettangolo (centro, ordinamento) continua a funzionare.
    punti = models.JSONField(default=list, blank=True)
    sort_order = models.PositiveIntegerField(default=100)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    MIN_PUNTI = 3
    MAX_PUNTI = 80

    class Meta:
        ordering = ["sort_order", "name", "id"]

    def __str__(self) -> str:
        return f"{self.layout.name} - {self.name}"

    @property
    def e_poligono(self) -> bool:
        return len(self.punti or []) >= self.MIN_PUNTI

    def poligono(self) -> list[tuple[float, float]]:
        """I vertici della forma: quelli disegnati o gli angoli del rettangolo."""
        if self.e_poligono:
            return [(float(x), float(y)) for x, y in self.punti]
        x, y = float(self.x_percent), float(self.y_percent)
        w, h = float(self.width_percent), float(self.height_percent)
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]

    def contiene(self, x, y) -> bool:
        """Il punto (in %) sta dentro la forma? Bordo compreso."""
        x, y = float(x), float(y)
        pts = self.poligono()
        dentro = False
        j = len(pts) - 1
        for i, (xi, yi) in enumerate(pts):
            xj, yj = pts[j]
            if min(xi, xj) <= x <= max(xi, xj) and min(yi, yj) <= y <= max(yi, yj):
                # sul lato
                if abs((xj - xi) * (y - yi) - (yj - yi) * (x - xi)) < 1e-9:
                    return True
            if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
                dentro = not dentro
            j = i
        return dentro

    def superficie(self) -> float:
        pts = self.poligono()
        return abs(sum(pts[i][0] * pts[i - 1][1] - pts[i - 1][0] * pts[i][1] for i in range(len(pts)))) / 2

    def centro(self) -> tuple[float, float]:
        """Baricentro della forma (per una «L» può cadere nell'angolo vuoto: è un'etichetta, non un test)."""
        pts = self.poligono()
        a = cx = cy = 0.0
        for i in range(len(pts)):
            x0, y0 = pts[i - 1]
            x1, y1 = pts[i]
            f = x0 * y1 - x1 * y0
            a += f
            cx += (x0 + x1) * f
            cy += (y0 + y1) * f
        if abs(a) < 1e-9:
            return (float(self.x_percent) + float(self.width_percent) / 2,
                    float(self.y_percent) + float(self.height_percent) / 2)
        return (cx / (3 * a), cy / (3 * a))

    def punto_interno(self) -> tuple[float, float]:
        """Un punto sicuramente dentro la forma, vicino al baricentro (per una «L» il baricentro può stare fuori)."""
        cx, cy = self.centro()
        if self.contiene(cx, cy):
            return (cx, cy)
        x, y = float(self.x_percent), float(self.y_percent)
        w, h = float(self.width_percent), float(self.height_percent)
        migliore = None
        for i in range(1, 20):
            for j in range(1, 20):
                px, py = x + w * i / 20, y + h * j / 20
                if self.contiene(px, py):
                    d = (px - cx) ** 2 + (py - cy) ** 2
                    if migliore is None or d < migliore[0]:
                        migliore = (d, px, py)
        return (migliore[1], migliore[2]) if migliore else (cx, cy)

    def imposta_punti(self, punti) -> None:
        """Salva i vertici (arrotondati, dentro la pianta) e riallinea il riquadro che li contiene."""
        from decimal import Decimal

        def _d(v):
            return Decimal(str(round(min(100.0, max(0.0, float(v))), 2)))

        pts = [(_d(x), _d(y)) for x, y in (punti or [])]
        if len(pts) < self.MIN_PUNTI:
            self.punti = []
            return
        self.punti = [[float(x), float(y)] for x, y in pts]
        xs = [x for x, _ in pts]
        ys = [y for _, y in pts]
        self.x_percent, self.y_percent = min(xs), min(ys)
        self.width_percent = max(max(xs) - min(xs), Decimal("0.5"))
        self.height_percent = max(max(ys) - min(ys), Decimal("0.5"))

    def clip_path(self) -> str:
        """``clip-path: polygon(...)`` in % del riquadro: il pulsante del reparto si clicca solo dentro la forma."""
        x, y = float(self.x_percent), float(self.y_percent)
        w, h = max(float(self.width_percent), 0.01), max(float(self.height_percent), 0.01)
        return "polygon(" + ", ".join(
            f"{(px - x) / w * 100:.2f}% {(py - y) / h * 100:.2f}%" for px, py in self.poligono()
        ) + ")"

    def etichetta_relativa(self) -> tuple[float, float]:
        """Dove mettere il nome del reparto, in % del riquadro: un punto dentro la forma."""
        px, py = self.punto_interno()
        x, y = float(self.x_percent), float(self.y_percent)
        w, h = max(float(self.width_percent), 0.01), max(float(self.height_percent), 0.01)
        return (round((px - x) / w * 100, 2), round((py - y) / h * 100, 2))

    def punti_relativi(self) -> str:
        """I vertici in % del riquadro, per ``clip-path``/SVG nelle pagine («x,y x,y …»)."""
        x, y = float(self.x_percent), float(self.y_percent)
        w, h = max(float(self.width_percent), 0.01), max(float(self.height_percent), 0.01)
        return " ".join(f"{(px - x) / w * 100:.2f},{(py - y) / h * 100:.2f}" for px, py in self.poligono())


class PlantLayoutMarker(models.Model):
    layout = models.ForeignKey(PlantLayout, on_delete=models.CASCADE, related_name="markers")
    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="plant_layout_markers")
    label = models.CharField(max_length=120, blank=True, default="")
    x_percent = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    y_percent = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    is_visible = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=100)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "asset__name", "id"]
        constraints = [
            models.UniqueConstraint(fields=["layout", "asset"], name="uniq_plant_layout_marker_layout_asset"),
        ]

    def __str__(self) -> str:
        return self.label or self.asset.asset_tag or f"Marker {self.pk}"


# Lunghezza massima del percorso generato per i documenti asset: resta sotto il
# ``max_length`` del campo ``AssetDocument.file`` (255) lasciando margine al
# suffisso che Django aggiunge quando il nome esiste gia' (``_a1b2c3d``).
ASSET_DOCUMENT_PATH_MAX_LENGTH = 200


def _asset_document_upload_to(instance, filename: str) -> str:
    """Percorso su disco di un documento asset: ``assets_documents/<id asset>/...``.

    Dal 02/12/2026 il percorso dipende solo dall'asset (non più da codice asset e
    cartella): spostare un file tra cartelle o rinominare l'asset non lascia il file
    in una cartella su disco «sbagliata». I file storici restano dove sono finché
    «Ottimizza archivio» non li riscrive.
    """
    asset_part = str(instance.asset_id or "tmp")
    suffix = Path(filename or "").suffix.lower()[:20]
    stem = slugify(Path(filename or "").stem)[:80] or "documento"
    stamp = timezone.now().strftime("%Y%m%d_%H%M%S")
    token = uuid.uuid4().hex[:8]
    prefix = f"{ASSET_DOCUMENT_DIR}/{asset_part}/{stamp}_{token}_"
    # Resta sotto il max_length del campo anche con nomi lunghi: altrimenti Django
    # alza SuspiciousFileOperation (pagina in errore 400).
    budget = ASSET_DOCUMENT_PATH_MAX_LENGTH - len(prefix) - len(suffix)
    if budget < len(stem):
        stem = stem[: max(budget, 0)].rstrip("-") or "doc"
    return f"{prefix}{stem}{suffix}"


ASSET_DOCUMENT_DIR = "assets_documents"


class AssetDocument(models.Model):
    CATEGORY_SPECIFICHE = "SPECIFICHE"
    CATEGORY_INTERVENTI = "INTERVENTI"
    CATEGORY_MANUALI = "MANUALI"
    CATEGORY_CHOICES = [
        (CATEGORY_SPECIFICHE, "Specifiche"),
        (CATEGORY_INTERVENTI, "Interventi"),
        (CATEGORY_MANUALI, "Manuali"),
    ]

    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="documents")
    # Codice della cartella documento: una delle CATEGORY_CHOICES di base oppure
    # lo slug di una AssetCategoryDocumentFolder extra configurata sulla categoria.
    category = models.CharField(max_length=60, choices=CATEGORY_CHOICES, default=CATEGORY_SPECIFICHE, db_index=True)
    file = models.FileField(
        upload_to=_asset_document_upload_to,
        storage=PrivateAssetDocumentStorage(),
        max_length=255,
    )
    original_name = models.CharField(max_length=255, blank=True, default="")
    relative_folder = models.CharField(
        max_length=400,
        blank=True,
        default="",
        help_text="Percorso relativo della cartella di origine (upload 'Carica cartella'); vuoto per i file singoli.",
    )
    notes = models.CharField(max_length=255, blank=True, default="")
    # Peso reale del file (in chiaro, non quello cifrato su disco) e impronta
    # SHA-256 del file come è stato caricato: servono a mostrare il peso giusto,
    # sommare le cartelle e riconoscere i file caricati due volte. Vuoti sui
    # documenti storici finché «Ottimizza archivio» non li calcola.
    size_bytes = models.BigIntegerField(null=True, blank=True)
    sha256 = models.CharField(max_length=64, blank=True, default="", db_index=True)
    document_date = models.DateField(null=True, blank=True)
    # Scadenza del documento (certificato, verbale di verifica, attestato):
    # compare nella scheda e nello Scadenzario quando si avvicina.
    data_scadenza = models.DateField(null=True, blank=True, db_index=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="asset_documents_uploaded",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["category", "-created_at", "-id"]

    def __str__(self) -> str:
        return f"AssetDocument<{self.asset.asset_tag}:{self.category}>"

    def save(self, *args, **kwargs):
        if not self.original_name and self.file:
            self.original_name = Path(self.file.name).name[:255]
        super().save(*args, **kwargs)

    # Il file su disco si toglie nel post_delete (anche quando il documento sparisce
    # insieme al suo asset): ``services.archivio_documenti.elimina_file_del_documento``.


class AssetCategoryDocumentFolder(models.Model):
    """Cartella documento extra configurata su una AssetCategory.

    Si aggiunge alle tre cartelle di base (specifiche/interventi/manuali) e vale
    per tutti gli asset di quella categoria. Lo ``slug`` e la chiave stabile
    salvata in ``AssetDocument.category``.
    Il ``name`` e solo l etichetta mostrata e si puo rinominare (lo slug resta
    quello originale); la disattivazione (soft-delete) e consentita solo se
    nessun documento la usa.
    """

    category = models.ForeignKey(
        AssetCategory,
        on_delete=models.CASCADE,
        related_name="document_folders",
    )
    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=60)
    is_active = models.BooleanField(default=True)
    # Facoltativa: non compare da sola sugli asset della categoria; si aggiunge
    # a un asset da «Cartelle della categoria» nei suoi Documenti.
    facoltativa = models.BooleanField(default=False)
    order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "name", "id"]
        unique_together = [("category", "slug")]

    def __str__(self) -> str:
        return f"AssetCategoryDocumentFolder<{self.category_id}:{self.slug}>"


class AssetDocumentFolder(models.Model):
    """Cartella documento di un solo asset (le cartelle di categoria valgono per tutti).

    Lo ``slug`` e' la chiave salvata in ``AssetDocument.category``: non coincide mai
    con una cartella di base o con una cartella della categoria dell'asset.
    """

    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="document_folders")
    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=60)
    is_active = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "name", "id"]
        unique_together = [("asset", "slug")]
        verbose_name = "Cartella documento dell'asset"
        verbose_name_plural = "Cartelle documento dell'asset"

    def __str__(self) -> str:
        return f"AssetDocumentFolder<{self.asset_id}:{self.slug}>"


class AssetQrPubblico(models.Model):
    """Cosa mostra il link pubblico del QR di un asset (audit P3, 23/11/2026).

    Senza riga valgono i valori di base: solo la cartella «Manuali» e nessun
    caricamento di file dal QR. Tabella a parte per non toccare quella degli asset.
    """

    CARTELLE_DEFAULT = ["MANUALI"]

    asset = models.OneToOneField(Asset, on_delete=models.CASCADE, related_name="qr_pubblico")
    cartelle = models.JSONField(default=list, blank=True)  # codici AssetDocument.category visibili
    caricamento_file = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Contenuti del QR pubblico"
        verbose_name_plural = "Contenuti del QR pubblico"

    def __str__(self) -> str:
        return f"AssetQrPubblico<{self.asset_id}>"


class AssetTimelineEntry(models.Model):
    """Voce inserita a mano nella timeline di vita di un asset.

    La timeline della scheda asset si costruisce dagli eventi che il portale
    conosce (registrazione a inventario, assegnazione, messa in servizio). Molti
    fatti reali pero' non passano dal portale: un fermo macchina, un trasloco di
    reparto, un collaudo eseguito dal fornitore, una modifica strutturale. Queste
    voci li registrano a mano e vengono unite agli eventi automatici nello stesso
    ordine cronologico.
    """

    COLOR_BLUE = "blue"
    COLOR_GREEN = "green"
    COLOR_AMBER = "amber"
    COLOR_CHOICES = [
        (COLOR_BLUE, "Blu (informativo)"),
        (COLOR_GREEN, "Verde (positivo)"),
        (COLOR_AMBER, "Ambra (attenzione)"),
    ]

    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="timeline_entries")
    event_date = models.DateField(
        db_index=True,
        help_text="Data in cui l'evento e' accaduto, non quella di inserimento.",
    )
    title = models.CharField(max_length=160)
    tag = models.CharField(
        max_length=40,
        blank=True,
        default="",
        help_text="Etichetta breve accanto al titolo (es. FERMO, TRASLOCO, COLLAUDO).",
    )
    description = models.TextField(blank=True, default="")
    meta = models.CharField(
        max_length=120,
        blank=True,
        default="",
        help_text="Riferimento libero: reparto, fornitore, persona.",
    )
    color = models.CharField(max_length=10, choices=COLOR_CHOICES, default=COLOR_BLUE)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="asset_timeline_entries",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-event_date", "-id"]
        indexes = [
            models.Index(fields=["asset", "event_date"], name="assettl_asset_date_idx"),
        ]

    def __str__(self) -> str:
        return f"AssetTimelineEntry<{self.asset_id}:{self.event_date}>"


class AssetTimelineHiddenEvent(models.Model):
    """Evento automatico della timeline nascosto a mano su un singolo asset.

    Gli eventi che il portale deduce dai dati dell'asset (registrazione a
    inventario, assegnazione, provisioning, messa in servizio) non sono righe di
    database: si ricalcolano a ogni apertura della scheda. Per renderli
    "eliminabili" come le voci manuali si registra qui la scelta di nasconderli,
    per asset e per chiave evento; alla costruzione della timeline le chiavi
    presenti vengono saltate. Il dato originale dell'asset resta intatto.
    """

    KEY_ASSIGNMENT = "assignment"
    KEY_INVENTORY = "inventory"
    KEY_PROVISIONING = "provisioning"
    KEY_MACHINE_START = "machine_start"
    KEY_CHOICES = [
        (KEY_ASSIGNMENT, "Assegnazione"),
        (KEY_INVENTORY, "Registrazione inventario"),
        (KEY_PROVISIONING, "Acquisto / Provisioning"),
        (KEY_MACHINE_START, "Messa in servizio macchina"),
    ]

    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="timeline_hidden_events")
    event_key = models.CharField(
        max_length=40,
        choices=KEY_CHOICES,
        help_text="Chiave dell'evento automatico da non mostrare in timeline.",
    )
    hidden_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="asset_timeline_hidden_events",
    )
    hidden_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["asset_id", "event_key"]
        unique_together = [("asset", "event_key")]

    def __str__(self) -> str:
        return f"AssetTimelineHiddenEvent<{self.asset_id}:{self.event_key}>"


def default_asset_label_body_fields() -> list[str]:
    return ["asset_type", "reparto", "serial_number"]


def _asset_label_logo_upload_to(instance, filename: str) -> str:
    suffix = Path(filename or "").suffix.lower()[:10]
    stem = slugify(Path(filename or "").stem)[:80] or "logo"
    token = uuid.uuid4().hex[:8]
    code = slugify(instance.code or "default")[:40] or "default"
    return f"assets_label_templates/{code}/{token}_{stem}{suffix}"


class AssetLabelTemplate(models.Model):
    SCOPE_DEFAULT = "DEFAULT"
    SCOPE_ASSET_TYPE = "ASSET_TYPE"
    SCOPE_ASSET = "ASSET"
    SCOPE_CHOICES = [
        (SCOPE_DEFAULT, "Generale"),
        (SCOPE_ASSET_TYPE, "Per tipologia asset"),
        (SCOPE_ASSET, "Per asset"),
    ]
    QR_POSITION_LEFT = "LEFT"
    QR_POSITION_RIGHT = "RIGHT"
    QR_POSITION_CHOICES = [
        (QR_POSITION_LEFT, "QR a sinistra"),
        (QR_POSITION_RIGHT, "QR a destra"),
    ]
    LOGO_ALIGNMENT_LEFT = "LEFT"
    LOGO_ALIGNMENT_CENTER = "CENTER"
    LOGO_ALIGNMENT_RIGHT = "RIGHT"
    LOGO_ALIGNMENT_CHOICES = [
        (LOGO_ALIGNMENT_LEFT, "Logo a sinistra"),
        (LOGO_ALIGNMENT_CENTER, "Logo centrato"),
        (LOGO_ALIGNMENT_RIGHT, "Logo a destra"),
    ]

    code = models.SlugField(max_length=40, unique=True, default="default")
    scope = models.CharField(max_length=20, choices=SCOPE_CHOICES, default=SCOPE_DEFAULT, db_index=True)
    asset_type = models.CharField(max_length=20, choices=Asset.TYPE_CHOICES, blank=True, default="", db_index=True)
    asset = models.OneToOneField(
        Asset,
        on_delete=models.CASCADE,
        related_name="label_template_override",
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=120, default="Etichetta predefinita")
    page_width_mm = models.PositiveIntegerField(default=100)
    page_height_mm = models.PositiveIntegerField(default=62)
    qr_size_mm = models.PositiveIntegerField(default=24)
    qr_position = models.CharField(max_length=10, choices=QR_POSITION_CHOICES, default=QR_POSITION_RIGHT)
    show_logo = models.BooleanField(default=False)
    logo_file = models.FileField(upload_to=_asset_label_logo_upload_to, blank=True, default="")
    logo_height_mm = models.PositiveIntegerField(default=10)
    logo_alignment = models.CharField(max_length=10, choices=LOGO_ALIGNMENT_CHOICES, default=LOGO_ALIGNMENT_LEFT)
    title_font_size_pt = models.PositiveIntegerField(default=16)
    body_font_size_pt = models.PositiveIntegerField(default=8)
    show_border = models.BooleanField(default=True)
    border_radius_mm = models.PositiveIntegerField(default=4)
    show_field_labels = models.BooleanField(default=True)
    show_target_label = models.BooleanField(default=True)
    show_help_text = models.BooleanField(default=True)
    show_target_url = models.BooleanField(default=True)
    background_color = models.CharField(max_length=7, default="#FFFFFF")
    border_color = models.CharField(max_length=7, default="#111827")
    text_color = models.CharField(max_length=7, default="#0F172A")
    accent_color = models.CharField(max_length=7, default="#1D4ED8")
    title_primary_field = models.CharField(max_length=40, default="asset_tag")
    title_secondary_field = models.CharField(max_length=40, default="name")
    body_fields = models.JSONField(default=default_asset_label_body_fields, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["scope", "asset_type", "code", "id"]

    def __str__(self) -> str:
        return f"AssetLabelTemplate<{self.code}>"

    def scope_display_label(self) -> str:
        if self.scope == self.SCOPE_ASSET and self.asset_id and self.asset:
            return f"Asset {self.asset.asset_tag}"
        if self.scope == self.SCOPE_ASSET_TYPE and self.asset_type:
            type_labels = dict(Asset.TYPE_CHOICES)
            return type_labels.get(self.asset_type, self.asset_type)
        return "Generale"

    def _computed_scope(self) -> str:
        if self.asset_id:
            return self.SCOPE_ASSET
        if self.asset_type:
            return self.SCOPE_ASSET_TYPE
        return self.SCOPE_DEFAULT

    def _computed_code(self) -> str:
        if self.scope == self.SCOPE_ASSET and self.asset_id:
            return f"asset-{self.asset_id}"
        if self.scope == self.SCOPE_ASSET_TYPE and self.asset_type:
            return f"type-{self.asset_type.lower()}"
        return "default"

    def _default_name(self) -> str:
        if self.scope == self.SCOPE_ASSET and self.asset_id and self.asset:
            asset_label = self.asset.asset_tag or self.asset.name or f"Asset {self.asset_id}"
            return f"Etichetta {asset_label}"
        if self.scope == self.SCOPE_ASSET_TYPE and self.asset_type:
            type_labels = dict(Asset.TYPE_CHOICES)
            return f"Etichetta {type_labels.get(self.asset_type, self.asset_type)}"
        return "Etichetta predefinita"

    def _logo_is_shared(self, file_name: str) -> bool:
        if not file_name:
            return False
        qs = AssetLabelTemplate.objects.filter(logo_file=file_name)
        if self.pk:
            qs = qs.exclude(pk=self.pk)
        return qs.exists()

    def save(self, *args, **kwargs):
        previous_name = ""
        previous_storage = None
        if self.pk:
            previous = AssetLabelTemplate.objects.filter(pk=self.pk).only("logo_file").first()
            if previous and previous.logo_file and previous.logo_file.name != getattr(self.logo_file, "name", ""):
                previous_name = previous.logo_file.name
                previous_storage = previous.logo_file.storage
        self.scope = self._computed_scope()
        if self.scope == self.SCOPE_ASSET:
            self.asset_type = ""
        elif self.scope == self.SCOPE_DEFAULT:
            self.asset_type = ""
            self.asset = None
        else:
            self.asset = None
        self.code = self._computed_code()
        if not (self.name or "").strip():
            self.name = self._default_name()
        super().save(*args, **kwargs)
        if previous_storage and previous_name and not self._logo_is_shared(previous_name) and previous_storage.exists(previous_name):
            previous_storage.delete(previous_name)

    def delete(self, *args, **kwargs):
        storage = self.logo_file.storage if self.logo_file else None
        file_name = self.logo_file.name if self.logo_file else ""
        super().delete(*args, **kwargs)
        if storage and file_name and not self._logo_is_shared(file_name) and storage.exists(file_name):
            storage.delete(file_name)


class AssetReportSchedule(models.Model):
    class Frequency(models.TextChoices):
        ONCE = "ONCE", "Una sola volta"
        DAILY = "DAILY", "Giornaliera"
        WEEKLY = "WEEKLY", "Settimanale"
        MONTHLY = "MONTHLY", "Mensile"

    name = models.CharField("Nome report", max_length=120)
    asset_type = models.CharField("Tipo asset", max_length=20, blank=True, choices=Asset.TYPE_CHOICES)
    asset_category = models.ForeignKey("AssetCategory", verbose_name="Categoria", null=True, blank=True, on_delete=models.PROTECT)
    reparto = models.CharField("Reparto", max_length=120, blank=True)
    include_snmp = models.BooleanField("Includi MFC e monitor SNMP collegati", default=True)
    export_pdf = models.BooleanField("PDF", default=True)
    export_excel = models.BooleanField("Excel", default=True)
    frequency = models.CharField("Frequenza", max_length=10, choices=Frequency.choices, default=Frequency.MONTHLY)
    next_run = models.DateTimeField("Prossima estrazione")
    anchor_day = models.PositiveSmallIntegerField(default=1)
    enabled = models.BooleanField("Attiva", default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "pk"]

    def __str__(self):
        return self.name


class AssetReportRun(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "In coda"
        RUNNING = "RUNNING", "In elaborazione"
        DONE = "DONE", "Disponibile"
        ERROR = "ERROR", "Errore"

    schedule = models.ForeignKey(AssetReportSchedule, related_name="runs", on_delete=models.PROTECT)
    due_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True)
    completed_at = models.DateTimeField(null=True)
    enqueued_at = models.DateTimeField(null=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    configuration = models.JSONField(default=dict)
    scope_key = models.CharField(max_length=64, db_index=True)
    snapshot = models.JSONField(default=dict)
    error = models.CharField(max_length=500, blank=True)
    # Archivi privati nel DB: nessun URL pubblico sotto MEDIA_URL.
    pdf_content = models.BinaryField(null=True, editable=False)
    excel_content = models.BinaryField(null=True, editable=False)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [models.UniqueConstraint(fields=["schedule", "due_at"], name="asset_report_due_unique")]


class AssetReportDefinition(models.Model):
    code = models.SlugField(max_length=80, unique=True)
    label = models.CharField(max_length=120)
    description = models.CharField(max_length=255, blank=True, default="")
    sort_order = models.IntegerField(default=100)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "label", "id"]

    def __str__(self) -> str:
        return self.label


def _asset_report_template_upload_to(instance, filename: str) -> str:
    suffix = Path(filename or "").suffix.lower()[:20]
    stem = slugify(Path(filename or "").stem)[:80] or "template-report"
    token = uuid.uuid4().hex[:8]
    report_code = slugify(instance.report_code or "generic")[:40] or "generic"
    return f"assets_report_templates/{report_code}/{token}_{stem}{suffix}"


class AssetReportTemplate(models.Model):
    REPORT_ASSET_DETAIL = "asset-detail"
    REPORT_WORK_MACHINE_MAINTENANCE = "work-machine-maintenance-month"

    report_code = models.SlugField(max_length=80, db_index=True)
    name = models.CharField(max_length=120)
    version = models.CharField(max_length=40, blank=True, default="")
    description = models.CharField(max_length=255, blank=True, default="")
    file = models.FileField(upload_to=_asset_report_template_upload_to)
    original_name = models.CharField(max_length=255, blank=True, default="")
    is_active = models.BooleanField(default=True, db_index=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="asset_report_templates_uploaded",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["report_code", "-is_active", "-updated_at", "-id"]

    def __str__(self) -> str:
        return f"{self.report_code} - {self.name}"

    def save(self, *args, **kwargs):
        previous_name = ""
        previous_storage = None
        if self.pk:
            previous = AssetReportTemplate.objects.filter(pk=self.pk).only("file").first()
            if previous and previous.file and previous.file.name != getattr(self.file, "name", ""):
                previous_name = previous.file.name
                previous_storage = previous.file.storage
        if not self.original_name and self.file:
            self.original_name = Path(self.file.name).name[:255]
        super().save(*args, **kwargs)
        if self.is_active:
            AssetReportTemplate.objects.exclude(pk=self.pk).filter(
                report_code=self.report_code,
                is_active=True,
            ).update(is_active=False)
        if previous_storage and previous_name and previous_storage.exists(previous_name):
            previous_storage.delete(previous_name)

    def delete(self, *args, **kwargs):
        storage = self.file.storage if self.file else None
        file_name = self.file.name if self.file else ""
        super().delete(*args, **kwargs)
        if storage and file_name and storage.exists(file_name):
            storage.delete(file_name)


class FailureCode(models.Model):
    """Tassonomia dei guasti: problema (cosa si vede), causa (perche'), rimedio (cosa si fa).

    ``asset_category`` vuoto = valido per tutte le categorie; altrimenti vale per
    quella categoria e per le sue sotto-categorie. Un codice usato da un intervento
    non si cancella (PROTECT): si disattiva.
    """

    KIND_PROBLEM = "PROBLEM"
    KIND_CAUSE = "CAUSE"
    KIND_REMEDY = "REMEDY"
    KIND_CHOICES = [
        (KIND_PROBLEM, "Problema"),
        (KIND_CAUSE, "Causa"),
        (KIND_REMEDY, "Rimedio"),
    ]

    kind = models.CharField(max_length=10, choices=KIND_CHOICES, db_index=True)
    code = models.SlugField(max_length=50)
    label = models.CharField(max_length=150)
    asset_category = models.ForeignKey(
        AssetCategory,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="failure_codes",
        help_text="Vuoto = valido per tutte le categorie.",
    )
    is_active = models.BooleanField(default=True, db_index=True)
    sort_order = models.PositiveIntegerField(default=100)

    class Meta:
        ordering = ["kind", "sort_order", "label", "id"]
        verbose_name = "Codice guasto"
        verbose_name_plural = "Codici guasto"
        constraints = [
            # Unico per categoria; per i globali (categoria vuota) un indice a parte:
            # su SQL Server un vincolo con colonna nullable va filtrato.
            models.UniqueConstraint(
                fields=["kind", "code", "asset_category"],
                condition=models.Q(asset_category__isnull=False),
                name="uniq_failure_code_per_category",
            ),
            models.UniqueConstraint(
                fields=["kind", "code"],
                condition=models.Q(asset_category__isnull=True),
                name="uniq_failure_code_global",
            ),
        ]

    def __str__(self) -> str:
        return self.label


class WorkOrder(models.Model):
    # Prefisso di reference_batch per gli OdL creati insieme in un'unica
    # registrazione multi-asset: distingue questo raggruppamento (numerazione
    # display "342-1", "342-2") dagli altri usi di reference_batch (dedup
    # generazione automatica da regola, import storico).
    BATCH_REFERENCE_PREFIX = "MULTI-"

    KIND_PREVENTIVE = "PREVENTIVE"
    KIND_CORRECTIVE = "CORRECTIVE"
    KIND_SAFETY = "SAFETY"
    KIND_CALIBRATION = "CALIBRATION"
    KIND_OTHER = "OTHER"
    KIND_CHOICES = [
        (KIND_PREVENTIVE, "Preventiva"),
        (KIND_CORRECTIVE, "Correttiva"),
        (KIND_SAFETY, "Sicurezza"),
        (KIND_CALIBRATION, "Taratura"),
        (KIND_OTHER, "Altro"),
    ]

    STATUS_OPEN = "OPEN"
    STATUS_DONE = "DONE"
    STATUS_CANCELED = "CANCELED"
    STATUS_CHOICES = [
        (STATUS_OPEN, "Aperta"),
        (STATUS_DONE, "Chiusa"),
        (STATUS_CANCELED, "Annullata"),
    ]

    ORIGIN_PERIODIC = "PERIODIC"
    ORIGIN_MANUAL = "MANUAL"
    ORIGIN_TICKET = "TICKET"
    ORIGIN_CHOICES = [
        (ORIGIN_PERIODIC, "Periodica"),
        (ORIGIN_MANUAL, "Manuale"),
        (ORIGIN_TICKET, "Da ticket"),
    ]

    OUTCOME_RESOLVED = "RESOLVED"
    OUTCOME_RESOLVED_TEMP = "RESOLVED_TEMP"
    OUTCOME_NOT_RESOLVED = "NOT_RESOLVED"
    OUTCOME_CHOICES = [
        (OUTCOME_RESOLVED, "Risolto"),
        (OUTCOME_RESOLVED_TEMP, "Risolto temporaneamente"),
        (OUTCOME_NOT_RESOLVED, "Non risolto"),
    ]

    PRIORITY_URGENT = "URGENT"
    PRIORITY_NORMAL = "NORMAL"
    PRIORITY_LOW = "LOW"
    PRIORITY_CHOICES = [
        (PRIORITY_URGENT, "Urgente"),
        (PRIORITY_NORMAL, "Normale"),
        (PRIORITY_LOW, "Bassa"),
    ]

    OPSTATE_UNASSIGNED = "unassigned"
    OPSTATE_ASSIGNED = "assigned"
    OPSTATE_IN_PROGRESS = "in_progress"
    OPSTATE_WAITING = "waiting"
    OPSTATE_LABELS = {
        OPSTATE_UNASSIGNED: "Da assegnare",
        OPSTATE_ASSIGNED: "Assegnato",
        OPSTATE_IN_PROGRESS: "In corso",
        OPSTATE_WAITING: "In attesa",
    }

    FAILURE_CAUSE_ELECTRICAL = "ELECTRICAL"
    FAILURE_CAUSE_MECHANICAL = "MECHANICAL"
    FAILURE_CAUSE_HYDRAULIC = "HYDRAULIC"
    FAILURE_CAUSE_WEAR = "WEAR"
    FAILURE_CAUSE_OPERATOR_ERROR = "OPERATOR_ERROR"
    FAILURE_CAUSE_OTHER = "OTHER"
    FAILURE_CAUSE_CHOICES = [
        (FAILURE_CAUSE_ELECTRICAL, "Elettrica"),
        (FAILURE_CAUSE_MECHANICAL, "Meccanica"),
        (FAILURE_CAUSE_HYDRAULIC, "Idraulica"),
        (FAILURE_CAUSE_WEAR, "Usura"),
        (FAILURE_CAUSE_OPERATOR_ERROR, "Errore operatore"),
        (FAILURE_CAUSE_OTHER, "Altro"),
    ]

    WAIT_REASON_RICAMBIO = "RICAMBIO"
    WAIT_REASON_FORNITORE = "FORNITORE"
    WAIT_REASON_PRODUZIONE = "PRODUZIONE"
    WAIT_REASON_AUTORIZZAZIONE = "AUTORIZZAZIONE"
    WAIT_REASON_ALTRO = "ALTRO"
    WAIT_REASON_CHOICES = [
        (WAIT_REASON_RICAMBIO, "Ricambio"),
        (WAIT_REASON_FORNITORE, "Fornitore"),
        (WAIT_REASON_PRODUZIONE, "Produzione"),
        (WAIT_REASON_AUTORIZZAZIONE, "Autorizzazione"),
        (WAIT_REASON_ALTRO, "Altro"),
    ]

    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="workorders")
    periodic_verification = models.ForeignKey(
        PeriodicVerification,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="workorders",
    )
    supplier = models.ForeignKey(
        "anagrafica.Fornitore",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="asset_workorders",
    )
    # Chi esegue: personale interno (squadra manutenzione) o ditta esterna.
    # Vuoto = intervento registrato prima della scelta esplicita: si deduce
    # dalla ditta (vedi ``effective_execution_mode``).
    EXECUTION_INTERNAL = "INTERNAL"
    EXECUTION_EXTERNAL = "EXTERNAL"
    EXECUTION_MODE_CHOICES = [
        (EXECUTION_INTERNAL, "Interna"),
        (EXECUTION_EXTERNAL, "Esterna (ditta terza)"),
    ]
    execution_mode = models.CharField(
        max_length=20,
        choices=EXECUTION_MODE_CHOICES,
        blank=True,
        default="",
        help_text="Interna (squadra manutenzione) o esterna (ditta terza).",
    )
    maintenance_rule = models.ForeignKey(
        "MaintenanceRule",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="workorders",
    )
    assistance_contract = models.ForeignKey(
        "AssistanceContract",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="workorders",
    )
    ticket = models.ForeignKey(
        "tickets.Ticket",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="workorders_generati",
        help_text="Ticket manutenzione che ha originato questo OdL (opzionale)",
    )
    covered_by_contract = models.BooleanField(default=False, db_index=True)
    kind = models.CharField(max_length=20, choices=KIND_CHOICES, default=KIND_OTHER)
    priority = models.CharField(
        max_length=10,
        choices=PRIORITY_CHOICES,
        default=PRIORITY_NORMAL,
        db_index=True,
        help_text="Urgenza dichiarata dell'intervento (non dedotta dall'anzianità di apertura).",
    )
    due_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Scadenza esplicita entro cui l'intervento andrebbe concluso (opzionale).",
    )
    started_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Timestamp di inizio lavorazione effettiva (bottone 'Inizia intervento').",
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_OPEN)
    origin = models.CharField(
        max_length=20,
        choices=ORIGIN_CHOICES,
        default=ORIGIN_MANUAL,
        db_index=True,
        help_text="Origine della manutenzione (periodica, manuale, da ticket)",
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="workorders_assigned",
        help_text="Manutentore assegnato all'intervento",
    )
    executed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="workorders_executed",
        help_text="Tecnico/manutentore che ha eseguito la manutenzione",
    )
    reference_batch = models.CharField(
        max_length=100,
        blank=True,
        default="",
        help_text="Riferimento batch/regola per manutenzioni generate in blocco",
    )
    opened_at = models.DateTimeField(default=timezone.now)
    closed_at = models.DateTimeField(null=True, blank=True)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    resolution = models.TextField(blank=True, default="")
    failure_cause = models.CharField(
        max_length=20,
        choices=FAILURE_CAUSE_CHOICES,
        blank=True,
        default="",
        help_text="Causa del guasto, per statistiche di ricorrenza (opzionale).",
    )
    notes = models.TextField(blank=True, default="", help_text="Note aggiuntive sulla manutenzione")
    # Tassonomia guasti (facoltativa): il CharField ``failure_cause`` resta per i
    # report esistenti ed e' allineato quando la causa coincide con uno dei sei valori.
    failure_problem = models.ForeignKey(
        "FailureCode", on_delete=models.PROTECT, null=True, blank=True, related_name="workorders_as_problem",
        limit_choices_to={"kind": "PROBLEM"},
    )
    failure_cause_code = models.ForeignKey(
        "FailureCode", on_delete=models.PROTECT, null=True, blank=True, related_name="workorders_as_cause",
        limit_choices_to={"kind": "CAUSE"},
    )
    failure_remedy = models.ForeignKey(
        "FailureCode", on_delete=models.PROTECT, null=True, blank=True, related_name="workorders_as_remedy",
        limit_choices_to={"kind": "REMEDY"},
    )
    intervention_duration_minutes = models.PositiveIntegerField(default=0)
    downtime_minutes = models.PositiveIntegerField(default=0)
    labor_cost_eur = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        default=None,
    )
    materials_cost_eur = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        default=None,
    )
    cost_eur = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        default=None,
    )
    meter_value_at_close = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        default=None,
        help_text="Valore del contatore (ore/km/cicli) al momento della chiusura dell'OdL. "
                  "Compilato automaticamente dalla view di chiusura se l'asset ha un AssetMeter.",
    )
    is_waiting = models.BooleanField(
        default=False,
        db_index=True,
        help_text="Intervento in attesa (ricambio, fornitore, produzione, autorizzazione...). "
                  "Non cambia lo status OPEN: e' un'informazione ortogonale per non alterare "
                  "i filtri esistenti su STATUS_OPEN.",
    )
    wait_reason = models.CharField(max_length=20, choices=WAIT_REASON_CHOICES, blank=True, default="")
    wait_note = models.TextField(blank=True, default="")
    waiting_since = models.DateTimeField(null=True, blank=True)
    outcome = models.CharField(
        max_length=20,
        choices=OUTCOME_CHOICES,
        blank=True,
        default="",
        help_text="Esito della chiusura (Risolto / Risolto temporaneamente / Non risolto). "
                  "Vuoto per gli interventi ancora aperti o annullati.",
    )
    follow_up_date = models.DateField(
        null=True,
        blank=True,
        help_text="Data entro cui verificare un intervento chiuso come 'Risolto temporaneamente'.",
    )
    follow_up_of = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="follow_ups",
        help_text="Intervento originale di cui questo e' il follow-up di verifica.",
    )
    # Un problema trovato durante una manutenzione massiva riguarda UN asset, non il lotto:
    # il follow-up si aggancia all'occorrenza (e allo step checklist che l'ha rivelato).
    follow_up_occurrence = models.ForeignKey(
        "MaintenanceOccurrence",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="follow_ups",
        help_text="Occorrenza durante la quale e' emerso il problema.",
    )
    follow_up_checklist_item = models.ForeignKey(
        "WorkOrderChecklist",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="follow_ups",
        help_text="Step di checklist KO / fuori range che ha originato il follow-up.",
    )
    follow_up_reason = models.TextField(
        blank=True,
        default="",
        help_text="Anomalia rilevata che ha generato il follow-up.",
    )
    # Un OdL massivo raccoglie piu' occorrenze: `asset` resta l'asset capofila
    # (la prima occorrenza collegata) perche' tutte le viste storiche lo usano.
    # L'elenco reale degli asset e' `WorkOrder.occurrences`.
    is_massive = models.BooleanField(
        default=False,
        db_index=True,
        help_text="OdL che organizza piu' occorrenze su asset diversi.",
    )

    class Meta:
        ordering = ["-opened_at", "-id"]
        indexes = [
            # Elenchi e KPI: OdL aperti ordinati per anzianita'.
            models.Index(fields=["status", "opened_at"], name="idx_wo_status_opened"),
        ]

    def __str__(self) -> str:
        return f"WO#{self.id} {self.asset.asset_tag} {self.title}"

    def clean(self):
        if not self.asset_id:
            return
        if self.periodic_verification_id and self.periodic_verification:
            if not self.periodic_verification.assets.filter(pk=self.asset_id).exists():
                raise ValidationError({"periodic_verification": "La verifica selezionata non appartiene a questo asset."})
        if self.maintenance_rule_id and self.maintenance_rule:
            if self.maintenance_rule.asset_category_id != getattr(self.asset, "asset_category_id", None):
                raise ValidationError({"maintenance_rule": "La regola selezionata non appartiene alla categoria dell'asset."})
        if self.assistance_contract_id and self.assistance_contract:
            if not self.assistance_contract.applies_to_asset(self.asset):
                raise ValidationError({"assistance_contract": "Il contratto selezionato non copre questo asset."})
            if self.periodic_verification_id and getattr(self.periodic_verification, "supplier_id", None):
                if self.periodic_verification.supplier_id != self.assistance_contract.supplier_id:
                    raise ValidationError(
                        {"assistance_contract": "Il contratto selezionato usa un fornitore diverso dalla verifica."}
                    )
            if self.supplier_id and self.supplier_id != self.assistance_contract.supplier_id:
                raise ValidationError({"assistance_contract": "Il contratto selezionato appartiene a un fornitore diverso."})

    @property
    def resolved_total_cost_eur(self) -> Decimal | None:
        if self.cost_eur is not None:
            return self.cost_eur
        total = Decimal("0")
        has_component_cost = False
        if self.labor_cost_eur is not None:
            total += self.labor_cost_eur
            has_component_cost = True
        if self.materials_cost_eur is not None:
            total += self.materials_cost_eur
            has_component_cost = True
        return total if has_component_cost else None

    def close(
        self,
        *,
        status: str = STATUS_DONE,
        closed_at=None,
        resolution: str = "",
        downtime: int | None = None,
        cost: Decimal | None = None,
        labor_cost: Decimal | None = None,
        materials_cost: Decimal | None = None,
        intervention_duration: int | None = None,
        covered_by_contract: bool | None = None,
        assistance_contract: "AssistanceContract" | None = None,
    ):
        """Chiude (DONE) o annulla (CANCELED) l'intervento.

        ``status=OPEN`` e' rifiutato: un "Non risolto" registra l'esito e i dati
        dell'intervento ma lascia l'OdL aperto, e lo dice con
        ``record_outcome_keep_open()``. Prima ``close(status=OPEN)`` passava e
        "chiudere" poteva voler dire "lasciare aperto" senza che si vedesse.
        """
        if status == self.STATUS_OPEN:
            raise ValueError(
                "WorkOrder.close() non accetta lo stato OPEN: usa record_outcome_keep_open()."
            )
        self._apply_closure_data(
            status=status,
            closed_at=closed_at,
            resolution=resolution,
            downtime=downtime,
            cost=cost,
            labor_cost=labor_cost,
            materials_cost=materials_cost,
            intervention_duration=intervention_duration,
            covered_by_contract=covered_by_contract,
            assistance_contract=assistance_contract,
        )

    def record_outcome_keep_open(self, **kwargs) -> None:
        """Registra i dati di chiusura (durata, fermo, costi, risoluzione) lasciando
        l'intervento aperto: e' il percorso "Non risolto". Stessi argomenti di
        ``close()`` tranne ``status`` e ``closed_at``."""
        kwargs.pop("status", None)
        kwargs.pop("closed_at", None)
        self._apply_closure_data(status=self.STATUS_OPEN, closed_at=None, **kwargs)

    def _apply_closure_data(
        self,
        *,
        status: str,
        closed_at=None,
        resolution: str = "",
        downtime: int | None = None,
        cost: Decimal | None = None,
        labor_cost: Decimal | None = None,
        materials_cost: Decimal | None = None,
        intervention_duration: int | None = None,
        covered_by_contract: bool | None = None,
        assistance_contract: "AssistanceContract" | None = None,
    ):
        self.status = status
        self.closed_at = (closed_at or timezone.now()) if status != self.STATUS_OPEN else None
        if status == self.STATUS_DONE and not self.started_at:
            # "Registra intervento" chiude senza passare da "Inizia": valorizza
            # started_at qui cosi' i report che si aspettano un intervento avviato
            # (es. "Il mio turno") non vedono un OdL chiuso ma mai iniziato.
            self.started_at = self.closed_at
        if resolution:
            self.resolution = resolution
        if intervention_duration is not None:
            self.intervention_duration_minutes = max(0, int(intervention_duration))
        if downtime is not None:
            self.downtime_minutes = max(0, int(downtime))
        if labor_cost is not None:
            self.labor_cost_eur = labor_cost
        if materials_cost is not None:
            self.materials_cost_eur = materials_cost
        if covered_by_contract is not None:
            self.covered_by_contract = bool(covered_by_contract)
        if assistance_contract is not None:
            self.assistance_contract = assistance_contract
            if self.supplier_id is None and assistance_contract.supplier_id:
                self.supplier = assistance_contract.supplier
        elif covered_by_contract is False:
            self.assistance_contract = None
        if cost is not None:
            self.cost_eur = cost
        elif labor_cost is not None or materials_cost is not None:
            self.cost_eur = self.resolved_total_cost_eur
        self.full_clean()
        self.save(
            update_fields=[
                "status",
                "closed_at",
                "resolution",
                "intervention_duration_minutes",
                "downtime_minutes",
                "assigned_to",
                "executed_by",
                "labor_cost_eur",
                "materials_cost_eur",
                "supplier",
                "covered_by_contract",
                "assistance_contract",
                "cost_eur",
            ]
        )
        # La chiusura NON scrive piu' WorkMachine.next_maintenance_date. Era una
        # seconda fonte di verita' sulla scadenza, per giunta parziale: si aggiornava
        # solo per gli OdL con origin=PERIODIC, quindi chiudendo un'esecuzione
        # registrata a mano il campo restava indietro senza che nessuno lo notasse.
        # La scadenza vive nell'occorrenza (services/maintenance_domain).

    def set_waiting(self, *, reason: str, note: str = "") -> None:
        """Mette l'intervento in attesa. Non tocca ``status`` (resta OPEN):
        e' un'informazione ortogonale per non alterare i filtri esistenti
        su STATUS_OPEN sparsi in hub/scadenzario/dashboard."""
        self.is_waiting = True
        self.wait_reason = reason
        self.wait_note = note
        self.waiting_since = timezone.now()
        self.save(update_fields=["is_waiting", "wait_reason", "wait_note", "waiting_since"])

    def resume_from_waiting(self) -> None:
        self.is_waiting = False
        self.wait_reason = ""
        self.wait_note = ""
        self.waiting_since = None
        self.save(update_fields=["is_waiting", "wait_reason", "wait_note", "waiting_since"])

    @classmethod
    def mark_batch(cls, workorders: "list[WorkOrder]") -> None:
        """Collega insieme gli OdL creati da un'unica registrazione multi-asset
        cosi' che display_number li mostri come "342-1", "342-2", ecc. Un solo
        elemento non forma un batch: resta con il numero semplice."""
        if len(workorders) < 2:
            return
        reference_batch = f"{cls.BATCH_REFERENCE_PREFIX}{workorders[0].id}"
        cls.objects.filter(pk__in=[wo.pk for wo in workorders]).update(reference_batch=reference_batch)
        for wo in workorders:
            wo.reference_batch = reference_batch

    @property
    def effective_execution_mode(self) -> str:
        """Modalita' dichiarata, oppure dedotta dalla ditta per gli interventi storici."""
        if self.execution_mode:
            return self.execution_mode
        return self.EXECUTION_EXTERNAL if self.supplier_id else self.EXECUTION_INTERNAL

    @property
    def effective_execution_label(self) -> str:
        return dict(self.EXECUTION_MODE_CHOICES).get(self.effective_execution_mode, "")

    @property
    def display_number(self) -> str:
        """Numero da mostrare in UI: ``#<id>`` per un OdL isolato, oppure
        ``#<id-capofila>-<posizione>`` per gli OdL creati insieme in una
        registrazione multi-asset (vedi mark_workorder_batch)."""
        if self.reference_batch.startswith(self.BATCH_REFERENCE_PREFIX):
            sibling_ids = list(
                WorkOrder.objects.filter(reference_batch=self.reference_batch)
                .order_by("id")
                .values_list("id", flat=True)
            )
            if self.id in sibling_ids:
                leader_id = sibling_ids[0]
                position = sibling_ids.index(self.id) + 1
                return f"{leader_id}-{position}"
        return str(self.id)

    def assign(self, user) -> None:
        """Assegna l'intervento a ``user`` (drag&drop in board = 'prendo in carico').
        Non tocca started_at/is_waiting: solo il passaggio unassigned -> assigned."""
        if self.status != self.STATUS_OPEN:
            return
        self.assigned_to = user
        self.save(update_fields=["assigned_to"])

    def start(self, user=None) -> bool:
        """Segna l'inizio della lavorazione effettiva (bottone 'Inizia intervento').
        Idempotente: non sposta ``started_at`` se l'intervento e' gia' in corso.
        Riprende automaticamente da un'attesa, perche' premere "Inizia/Riprendi"
        e' l'unico gesto che il manutentore compie sul campo.

        Se l'OdL non era di nessuno, ``user`` se lo intesta. La coda resta condivisa:
        non si "prende in carico" un lavoro che non si comincia — ma dal momento in
        cui qualcuno lo comincia, gli altri devono vedere chi ci sta lavorando, e
        senza questo il nome non esisterebbe da nessuna parte (non c'e' un campo
        ``started_by``: il "quando" e' ``started_at``, il "chi" e' l'assegnatario).

        Ritorna True se l'intervento e' stato intestato ora, per il log della view.
        """
        if self.status != self.STATUS_OPEN:
            return False
        if self.is_waiting:
            self.resume_from_waiting()
        claimed = False
        fields: list[str] = []
        if not self.started_at:
            self.started_at = timezone.now()
            fields.append("started_at")
        if self.assigned_to_id is None and user is not None and getattr(user, "is_authenticated", False):
            self.assigned_to = user
            fields.append("assigned_to")
            claimed = True
        if fields:
            self.save(update_fields=fields)
        return claimed

    @property
    def operational_state(self) -> str | None:
        """Sotto-stato dentro OPEN, derivato senza un campo dedicato ridondante
        (evita di dover propagare un secondo stato in sync con is_waiting/started_at/
        assigned_to): None per gli OdL chiusi/annullati."""
        if self.status != self.STATUS_OPEN:
            return None
        if self.is_waiting:
            return self.OPSTATE_WAITING
        if self.started_at:
            return self.OPSTATE_IN_PROGRESS
        if self.assigned_to_id:
            return self.OPSTATE_ASSIGNED
        return self.OPSTATE_UNASSIGNED

    @property
    def operational_state_label(self) -> str:
        state = self.operational_state
        return self.OPSTATE_LABELS.get(state, "") if state else ""

    @property
    def is_overdue(self) -> bool:
        return bool(self.status == self.STATUS_OPEN and self.due_at and self.due_at < timezone.now())


class WorkOrderExecutionDay(models.Model):
    """Giorno effettivo in cui e' stata svolta attivita per un OdL."""

    work_order = models.ForeignKey(
        WorkOrder,
        on_delete=models.CASCADE,
        related_name="execution_days",
    )
    execution_date = models.DateField(db_index=True)
    notes = models.TextField(blank=True, default="")
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="completed_workorder_execution_days",
    )
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["execution_date", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["work_order", "execution_date"],
                name="assets_wo_execution_day_unique",
            ),
        ]
        verbose_name = "Giorno esecuzione intervento"
        verbose_name_plural = "Giorni esecuzione interventi"

    def __str__(self) -> str:
        return f"WO#{self.work_order_id} - {self.execution_date:%d-%m-%Y}"


def _workorder_attachment_upload_to(instance, filename: str) -> str:
    asset_tag = "asset-tmp"
    if instance.work_order_id and instance.work_order and instance.work_order.asset_id:
        asset_tag = instance.work_order.asset.asset_tag or f"asset-{instance.work_order.asset_id}"
    suffix = Path(filename or "").suffix.lower()[:20]
    stem = slugify(Path(filename or "").stem)[:80] or "allegato"
    stamp = timezone.now().strftime("%Y%m%d_%H%M%S")
    token = uuid.uuid4().hex[:8]
    return f"assets_workorders/{asset_tag}/{instance.work_order_id or 'tmp'}/{stamp}_{token}_{stem}{suffix}"


class WorkOrderAttachment(models.Model):
    work_order = models.ForeignKey(WorkOrder, on_delete=models.CASCADE, related_name="attachments")
    checklist_item = models.ForeignKey(
        "WorkOrderChecklist",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="photos",
        help_text="Valorizzato quando l'allegato è la foto di uno step checklist di tipo Foto.",
    )
    execution_day = models.ForeignKey(
        "WorkOrderExecutionDay",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="attachments",
        help_text="Giornata di esecuzione a cui appartiene il rapportino (un giorno puo' averne piu' di uno).",
    )
    file = models.FileField(upload_to=_workorder_attachment_upload_to, storage=PrivateAssetDocumentStorage())
    original_name = models.CharField(max_length=255, blank=True, default="")
    notes = models.CharField(max_length=255, blank=True, default="")
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="asset_workorder_attachments_uploaded",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"WOAttachment<{self.work_order_id}:{self.original_name or Path(self.file.name).name}>"

    def save(self, *args, **kwargs):
        if not self.original_name and self.file:
            self.original_name = Path(self.file.name).name[:255]
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        storage = self.file.storage if self.file else None
        file_name = self.file.name if self.file else ""
        super().delete(*args, **kwargs)
        if storage and file_name and storage.exists(file_name):
            storage.delete(file_name)


class WorkOrderLog(models.Model):
    work_order = models.ForeignKey(WorkOrder, on_delete=models.CASCADE, related_name="logs")
    ts = models.DateTimeField(default=timezone.now)
    note = models.TextField()
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="asset_workorder_logs",
    )

    class Meta:
        ordering = ["-ts", "-id"]

    def __str__(self) -> str:
        return f"WOLog<{self.work_order_id} {self.ts:%Y-%m-%d %H:%M}>"


class WorkOrderChecklist(models.Model):
    TYPE_YES_NO = "YES_NO"
    TYPE_MEASURE = "MEASURE"
    TYPE_TEXT = "TEXT"
    TYPE_PHOTO = "PHOTO"
    TYPE_CHOICES = [
        (TYPE_YES_NO, "Sì/No"),
        (TYPE_MEASURE, "Misura"),
        (TYPE_TEXT, "Testo"),
        (TYPE_PHOTO, "Foto"),
    ]

    work_order = models.ForeignKey(WorkOrder, on_delete=models.CASCADE, related_name="checklist_items")
    step_number = models.PositiveSmallIntegerField()
    description = models.CharField(max_length=255)
    step_type = models.CharField(max_length=10, choices=TYPE_CHOICES, default=TYPE_YES_NO)
    is_mandatory = models.BooleanField(
        default=False,
        help_text="Step obbligatorio/di sicurezza: blocca la chiusura dell'OdL finché non è completo o saltato con motivazione.",
    )
    is_done = models.BooleanField(default=False, db_index=True)
    done_at = models.DateTimeField(null=True, blank=True)
    done_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="workorder_checklist_done",
    )
    unit = models.CharField(max_length=20, blank=True, default="", help_text="Unità di misura (solo step Misura).")
    range_min = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    range_max = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    value_numeric = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    value_text = models.TextField(blank=True, default="")
    is_skipped = models.BooleanField(default=False)
    skip_reason = models.TextField(blank=True, default="")
    skipped_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="workorder_checklist_skipped",
    )
    skipped_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["work_order", "step_number", "id"]
        verbose_name = "Step checklist OdL"
        verbose_name_plural = "Step checklist OdL"

    def __str__(self) -> str:
        return f"WOChecklist<wo={self.work_order_id} step={self.step_number}>"

    def toggle(self, user) -> None:
        from django.utils import timezone as tz
        if self.is_done:
            self.is_done = False
            self.done_at = None
            self.done_by = None
        else:
            self.is_done = True
            self.done_at = tz.now()
            self.done_by = user
        self.save(update_fields=["is_done", "done_at", "done_by_id"])

    def set_value(self, *, value_numeric=None, value_text=None, user=None) -> None:
        """Valorizza uno step Misura o Testo. Un valore compilato conta come 'fatto'
        per uniformità con gli step Sì/No (badge, conteggio, filtri)."""
        from django.utils import timezone as tz
        if self.step_type == self.TYPE_MEASURE:
            self.value_numeric = value_numeric
        elif self.step_type == self.TYPE_TEXT:
            self.value_text = value_text or ""
        self.is_done = self.is_complete
        self.done_at = tz.now() if self.is_done else None
        self.done_by = user if self.is_done else None
        self.save(update_fields=["value_numeric", "value_text", "is_done", "done_at", "done_by_id"])

    def skip(self, *, reason: str, user=None) -> None:
        from django.utils import timezone as tz
        self.is_skipped = True
        self.skip_reason = reason
        self.skipped_by = user
        self.skipped_at = tz.now()
        self.save(update_fields=["is_skipped", "skip_reason", "skipped_by_id", "skipped_at"])

    def unskip(self) -> None:
        self.is_skipped = False
        self.skip_reason = ""
        self.skipped_by = None
        self.skipped_at = None
        self.save(update_fields=["is_skipped", "skip_reason", "skipped_by_id", "skipped_at"])

    @property
    def is_complete(self) -> bool:
        if self.step_type == self.TYPE_MEASURE:
            return self.value_numeric is not None
        if self.step_type == self.TYPE_TEXT:
            return bool(self.value_text.strip())
        if self.step_type == self.TYPE_PHOTO:
            return self.photos.exists()
        return self.is_done

    @property
    def is_out_of_range(self) -> bool:
        if self.step_type != self.TYPE_MEASURE or self.value_numeric is None:
            return False
        if self.range_min is not None and self.value_numeric < self.range_min:
            return True
        if self.range_max is not None and self.value_numeric > self.range_max:
            return True
        return False

    @property
    def blocks_closure(self) -> bool:
        return self.is_mandatory and not self.is_complete and not self.is_skipped


class AssetMaintenanceRuleState(models.Model):
    asset = models.ForeignKey(
        Asset,
        on_delete=models.CASCADE,
        related_name="maintenance_rule_states",
    )
    base_rule = models.ForeignKey(
        "MaintenanceRule",
        on_delete=models.CASCADE,
        related_name="asset_states",
    )
    last_execution_date = models.DateField(null=True, blank=True, db_index=True)
    last_work_order = models.ForeignKey(
        WorkOrder,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="maintenance_rule_states",
    )
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["asset__name", "base_rule__sort_order", "id"]
        verbose_name = "Stato manutenzione asset"
        verbose_name_plural = "Stati manutenzione asset"
        constraints = [
            models.UniqueConstraint(
                fields=["asset", "base_rule"],
                name="uniq_asset_maintenance_rule_state",
            )
        ]

    def __str__(self) -> str:
        asset_label = getattr(self.asset, "asset_tag", self.asset_id)
        rule_label = getattr(getattr(self.base_rule, "intervention_template", None), "label", self.base_rule_id)
        return f"{asset_label} - {rule_label}"

    def clean(self):
        self.notes = (self.notes or "").strip()
        if not self.asset_id:
            raise ValidationError({"asset": "Seleziona un asset."})
        if not self.base_rule_id:
            raise ValidationError({"base_rule": "Seleziona una regola base."})
        asset_category_id = getattr(self.asset, "asset_category_id", None)
        if asset_category_id != getattr(self.base_rule, "asset_category_id", None):
            raise ValidationError({"base_rule": "La regola selezionata non appartiene alla categoria dell'asset."})
        if self.last_work_order_id and getattr(self.last_work_order, "asset_id", None) != self.asset_id:
            raise ValidationError({"last_work_order": "Il work order collegato appartiene a un asset diverso."})


class AssetMeter(models.Model):
    METER_HOURS = "HOURS"
    METER_KM = "KM"
    METER_CYCLES = "CYCLES"
    METER_OTHER = "OTHER"
    METER_TYPE_CHOICES = [
        (METER_HOURS, "Ore"),
        (METER_KM, "Km"),
        (METER_CYCLES, "Cicli"),
        (METER_OTHER, "Altro"),
    ]
    SOURCE_MANUAL = "MANUAL"
    SOURCE_OPCUA = "OPCUA"
    SOURCE_SNMP = "SNMP"
    SOURCE_IMPORT = "IMPORT"
    SOURCE_MTCONNECT = "MTCONNECT"
    SOURCE_CHOICES = [
        (SOURCE_MANUAL, "Manuale"),
        (SOURCE_OPCUA, "OPC UA"),
        (SOURCE_SNMP, "SNMP"),
        (SOURCE_IMPORT, "Import"),
        (SOURCE_MTCONNECT, "MTConnect"),
    ]

    asset = models.ForeignKey(
        Asset,
        on_delete=models.CASCADE,
        related_name="meters",
    )
    meter_type = models.CharField(max_length=20, choices=METER_TYPE_CHOICES, db_index=True)
    current_value = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    unit_label = models.CharField(max_length=30, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_asset_meters",
    )
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    # Momento della LETTURA (dal collector o dichiarato da chi la registra): distinto
    # da ``updated_at``, che cambia anche per una modifica di etichetta o note.
    read_at = models.DateTimeField(null=True, blank=True, db_index=True)
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES, default=SOURCE_MANUAL)
    stale_after_hours = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Ore dopo le quali la lettura e' vecchia. Vuoto = impostazione generale (ASSETS_METER_STALE_HOURS).",
    )

    class Meta:
        ordering = ["asset__name", "meter_type", "id"]
        verbose_name = "Contatore asset"
        verbose_name_plural = "Contatori asset"
        constraints = [
            models.UniqueConstraint(
                fields=["asset", "meter_type"],
                name="uniq_asset_meter_type",
            )
        ]

    def __str__(self) -> str:
        label = self.unit_label or self.get_meter_type_display()
        return f"{self.asset} — {label}: {self.current_value}"

    @property
    def effective_stale_hours(self) -> int:
        configured = self.stale_after_hours
        if configured:
            return int(configured)
        return int(getattr(settings, "ASSETS_METER_STALE_HOURS", 168) or 168)

    @property
    def last_read_at(self):
        """Ultima lettura nota: ``read_at``, oppure ``updated_at`` per i contatori
        aggiornati prima che esistesse il campo."""
        return self.read_at or self.updated_at

    @property
    def is_stale(self) -> bool:
        last = self.last_read_at
        if last is None:
            return True
        return timezone.now() - last > timedelta(hours=self.effective_stale_hours)

    @property
    def freshness_tone(self) -> str:
        """Colore del badge: ok (fresca), warn (oltre meta' della soglia), muted (vecchia)."""
        last = self.last_read_at
        if last is None or self.is_stale:
            return "muted"
        if timezone.now() - last > timedelta(hours=self.effective_stale_hours / 2):
            return "warn"
        return "ok"

    @property
    def freshness_label(self) -> str:
        """«aggiornato 2 ore fa» / «lettura vecchia: 9 giorni»."""
        last = self.last_read_at
        if last is None:
            return "mai letto"
        hours = int((timezone.now() - last).total_seconds() // 3600)
        if hours < 1:
            age = "meno di un'ora"
        elif hours < 48:
            age = f"{hours} or{'a' if hours == 1 else 'e'}"
        else:
            age = f"{hours // 24} giorni"
        if self.is_stale:
            return f"lettura vecchia: {age}"
        return f"aggiornato {age} fa"

    def update_value(self, new_value, user) -> "AssetMeterHistory":
        """Compatibilita': usare ``assets.services.meters.record_meter_reading``."""
        old_value = self.current_value
        self.current_value = new_value
        self.updated_by = user
        self.save(update_fields=["current_value", "updated_by_id", "updated_at"])
        return AssetMeterHistory.objects.create(
            meter=self,
            old_value=old_value,
            new_value=new_value,
            recorded_by=user,
        )


class AssetMeterHistory(models.Model):
    meter = models.ForeignKey(
        AssetMeter,
        on_delete=models.CASCADE,
        related_name="history",
    )
    old_value = models.DecimalField(max_digits=12, decimal_places=2)
    new_value = models.DecimalField(max_digits=12, decimal_places=2)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="asset_meter_history_entries",
    )
    recorded_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True, db_index=True)
    source = models.CharField(max_length=10, choices=AssetMeter.SOURCE_CHOICES, default=AssetMeter.SOURCE_MANUAL)
    is_reset = models.BooleanField(
        default=False,
        help_text="Azzeramento o sostituzione del contatore: l'unico caso in cui il valore puo' scendere.",
    )
    note = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-recorded_at", "id"]
        verbose_name = "Storico contatore asset"
        verbose_name_plural = "Storico contatori asset"

    def __str__(self) -> str:
        return f"{self.meter} @ {self.recorded_at:%Y-%m-%d %H:%M}: {self.old_value} -> {self.new_value}"


class MeterIngestClient(models.Model):
    """Collector autorizzato a inviare letture dei contatori (es. OPC UA delle CNC).

    Il token in chiaro si vede una volta sola, alla creazione: a DB resta solo
    l'hash SHA-256. Solo rete interna: l'endpoint non va pubblicato su Entra
    Application Proxy (vedi docs/ai/05_SECURITY_BOUNDARIES.md).
    """

    name = models.CharField(max_length=120, unique=True)
    token_hash = models.CharField(max_length=64, unique=True, editable=False)
    is_active = models.BooleanField(default=True, db_index=True)
    all_meter_assets = models.BooleanField(
        default=False,
        help_text="Se attivo puo' scrivere su tutti gli asset che hanno un contatore; altrimenti solo su quelli elencati.",
    )
    allowed_assets = models.ManyToManyField(Asset, blank=True, related_name="meter_ingest_clients")
    # IP o reti CIDR da cui questo collector può chiamare, scritti nel portale (Macchine collegate):
    # si aggiungono a ASSETS_METER_INGEST_ALLOWED_IPS del .env.
    allowed_ips = models.TextField(blank=True, default="")
    last_seen_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="meter_ingest_clients_created",
    )
    notes = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["name", "id"]
        verbose_name = "Collector letture contatori"
        verbose_name_plural = "Collector letture contatori"

    def __str__(self) -> str:
        return self.name

    @staticmethod
    def hash_token(token: str) -> str:
        import hashlib

        return hashlib.sha256((token or "").encode("utf-8")).hexdigest()

    @classmethod
    def issue_token(cls) -> str:
        import secrets

        return secrets.token_urlsafe(32)

    def set_token(self, token: str) -> None:
        self.token_hash = self.hash_token(token)

    def can_write_asset(self, asset_id: int) -> bool:
        if self.all_meter_assets:
            return True
        return self.allowed_assets.filter(pk=asset_id).exists()

    @property
    def allowed_ips_list(self) -> list[str]:
        import re

        return [v for v in re.split(r"[\s,;]+", self.allowed_ips or "") if v]


class SparePart(models.Model):
    """Ricambio a magazzino: cosa c'e', cosa si consuma, cosa sta finendo.

    Volutamente minimo (una sola scorta, nessun ordine d'acquisto): la giacenza
    cambia solo con un movimento (``assets.services.spare_parts.register_movement``).
    """

    UNIT_PIECES = "pz"
    UNIT_METERS = "m"
    UNIT_LITERS = "l"
    UNIT_KG = "kg"
    UNIT_CHOICES = [
        (UNIT_PIECES, "pz"),
        (UNIT_METERS, "m"),
        (UNIT_LITERS, "l"),
        (UNIT_KG, "kg"),
    ]

    code = models.CharField(max_length=60, unique=True)
    description = models.CharField(max_length=255)
    unit = models.CharField(max_length=4, choices=UNIT_CHOICES, default=UNIT_PIECES)
    stock_qty = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    min_qty = models.DecimalField(
        max_digits=12, decimal_places=2, default=0,
        help_text="Scorta minima: a questo valore (o sotto) il ricambio risulta «sotto scorta».",
    )
    location = models.CharField(max_length=120, blank=True, default="", help_text="Scaffale / posizione.")
    unit_cost_eur = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    supplier = models.ForeignKey(
        "anagrafica.Fornitore",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="asset_spare_parts",
    )
    compatible_assets = models.ManyToManyField(Asset, blank=True, related_name="spare_parts")
    compatible_categories = models.ManyToManyField(AssetCategory, blank=True, related_name="spare_parts")
    is_active = models.BooleanField(default=True, db_index=True)
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["code", "id"]
        verbose_name = "Ricambio"
        verbose_name_plural = "Ricambi"

    def __str__(self) -> str:
        return f"{self.code} — {self.description}"

    @property
    def is_below_min(self) -> bool:
        return self.stock_qty <= self.min_qty


class SparePartMovement(models.Model):
    """Movimento di magazzino: carico, scarico (anche su un intervento), rettifica.

    ``qty`` e' sempre positiva: il verso lo dice ``kind``. Una rettifica porta la
    giacenza al valore contato (``qty``) ed e' l'unico modo di correggere un errore.
    """

    KIND_IN = "IN"
    KIND_OUT = "OUT"
    KIND_ADJUST = "ADJUST"
    KIND_CHOICES = [
        (KIND_IN, "Carico"),
        (KIND_OUT, "Scarico"),
        (KIND_ADJUST, "Rettifica inventario"),
    ]

    part = models.ForeignKey(SparePart, on_delete=models.PROTECT, related_name="movements")
    kind = models.CharField(max_length=8, choices=KIND_CHOICES, db_index=True)
    qty = models.DecimalField(max_digits=12, decimal_places=2)
    stock_after = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    work_order = models.ForeignKey(
        "WorkOrder", on_delete=models.SET_NULL, null=True, blank=True, related_name="spare_part_movements"
    )
    unit_cost_eur = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        help_text="Costo unitario al momento del movimento (resta anche se poi il prezzo cambia).",
    )
    note = models.CharField(max_length=255, blank=True, default="")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="spare_part_movements"
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "Movimento ricambio"
        verbose_name_plural = "Movimenti ricambi"

    def __str__(self) -> str:
        return f"{self.get_kind_display()} {self.qty} {self.part.unit} — {self.part.code}"

    @property
    def line_cost(self):
        if self.unit_cost_eur is None or self.kind != self.KIND_OUT:
            return None
        return (self.qty * self.unit_cost_eur).quantize(Decimal("0.01"))


class AssetCalendarEvent(models.Model):
    KIND_MAINTENANCE = "MAINTENANCE"
    KIND_ADMINISTRATIVE_DEADLINE = "ADMIN_DEADLINE"
    KIND_PERIODIC_VERIFICATION = "PERIODIC_VERIFICATION"
    KIND_ASSISTANCE_CONTRACT = "ASSISTANCE_CONTRACT"
    KIND_CHOICES = [
        (KIND_MAINTENANCE, "Manutenzione"),
        (KIND_ADMINISTRATIVE_DEADLINE, "Scadenza amministrativa"),
        (KIND_PERIODIC_VERIFICATION, "Verifica periodica"),
        (KIND_ASSISTANCE_CONTRACT, "Contratto assistenza"),
    ]

    asset = models.ForeignKey(
        Asset,
        on_delete=models.CASCADE,
        related_name="calendar_events",
    )
    event_kind = models.CharField(max_length=40, choices=KIND_CHOICES, default=KIND_MAINTENANCE, db_index=True)
    maintenance_rule = models.ForeignKey(
        "MaintenanceRule",
        on_delete=models.CASCADE,
        related_name="calendar_events",
        null=True,
        blank=True,
    )
    administrative_deadline = models.ForeignKey(
        "AssetAdministrativeDeadline",
        on_delete=models.CASCADE,
        related_name="calendar_events",
        null=True,
        blank=True,
    )
    periodic_verification = models.ForeignKey(
        "PeriodicVerification",
        on_delete=models.CASCADE,
        related_name="calendar_events",
        null=True,
        blank=True,
    )
    assistance_contract = models.ForeignKey(
        "AssistanceContract",
        on_delete=models.CASCADE,
        related_name="calendar_events",
        null=True,
        blank=True,
    )
    due_date = models.DateField(db_index=True)
    source_key = models.CharField(max_length=255, unique=True, db_index=True, default="")
    target_legacy_user_id = models.IntegerField(db_index=True)
    target_display_name = models.CharField(max_length=200, blank=True, default="")
    target_email = models.CharField(max_length=200)
    subject = models.CharField(max_length=255, blank=True, default="")
    transaction_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    graph_event_id = models.CharField(max_length=255, blank=True, default="", db_index=True)
    graph_event_web_link = models.CharField(max_length=1000, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="asset_calendar_events_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["due_date", "target_display_name", "target_email", "id"]
        verbose_name = "Evento calendario asset"
        verbose_name_plural = "Eventi calendario asset"

    def __str__(self) -> str:
        asset_label = getattr(self.asset, "asset_tag", self.asset_id)
        source_label = self.source_object_label
        target_label = self.target_display_name or self.target_email or self.target_legacy_user_id
        return f"{asset_label} - {source_label} - {target_label}"

    @property
    def source_object_label(self) -> str:
        if self.event_kind == self.KIND_MAINTENANCE and self.maintenance_rule_id:
            return getattr(getattr(self.maintenance_rule, "intervention_template", None), "label", "") or "Manutenzione"
        if self.event_kind == self.KIND_ADMINISTRATIVE_DEADLINE and self.administrative_deadline_id:
            return getattr(self.administrative_deadline, "title", "") or "Scadenza amministrativa"
        if self.event_kind == self.KIND_PERIODIC_VERIFICATION and self.periodic_verification_id:
            return getattr(self.periodic_verification, "name", "") or "Verifica periodica"
        if self.event_kind == self.KIND_ASSISTANCE_CONTRACT and self.assistance_contract_id:
            return getattr(self.assistance_contract, "title", "") or "Contratto assistenza"
        return self.get_event_kind_display() or "Evento asset"

    def clean(self):
        self.source_key = (self.source_key or "").strip()
        self.target_display_name = (self.target_display_name or "").strip()
        self.target_email = (self.target_email or "").strip()
        self.subject = (self.subject or "").strip()
        self.transaction_id = (self.transaction_id or "").strip()
        self.graph_event_id = (self.graph_event_id or "").strip()
        self.graph_event_web_link = (self.graph_event_web_link or "").strip()
        if not self.asset_id:
            raise ValidationError({"asset": "Seleziona un asset."})
        if not self.due_date:
            raise ValidationError({"due_date": "La data scadenza e obbligatoria."})
        if not self.source_key:
            raise ValidationError({"source_key": "Chiave sorgente evento obbligatoria."})
        if not int(self.target_legacy_user_id or 0):
            raise ValidationError({"target_legacy_user_id": "Seleziona un utente destinazione."})
        if not self.target_email:
            raise ValidationError({"target_email": "L'utente selezionato non ha un identificatore Outlook valido."})
        source_fields = {
            self.KIND_MAINTENANCE: bool(self.maintenance_rule_id),
            self.KIND_ADMINISTRATIVE_DEADLINE: bool(self.administrative_deadline_id),
            self.KIND_PERIODIC_VERIFICATION: bool(self.periodic_verification_id),
            self.KIND_ASSISTANCE_CONTRACT: bool(self.assistance_contract_id),
        }
        if self.event_kind not in source_fields:
            raise ValidationError({"event_kind": "Tipo evento non valido."})
        if not source_fields[self.event_kind]:
            raise ValidationError({"event_kind": "Collega l'evento alla sorgente coerente con il tipo selezionato."})
        if sum(1 for value in source_fields.values() if value) != 1:
            raise ValidationError("Associa un solo tipo di sorgente per evento calendario asset.")
        if self.maintenance_rule_id:
            asset_category_id = getattr(self.asset, "asset_category_id", None)
            if asset_category_id != getattr(self.maintenance_rule, "asset_category_id", None):
                raise ValidationError({"maintenance_rule": "La regola selezionata non appartiene alla categoria dell'asset."})
        if self.administrative_deadline_id and getattr(self.administrative_deadline, "asset_id", None) != self.asset_id:
            raise ValidationError({"administrative_deadline": "La scadenza selezionata appartiene a un asset diverso."})
        if self.periodic_verification_id and not self.periodic_verification.assets.filter(pk=self.asset_id).exists():
            raise ValidationError({"periodic_verification": "La verifica selezionata non e collegata a questo asset."})
        if self.assistance_contract_id and not self.assistance_contract.applies_to_asset(self.asset):
            raise ValidationError({"assistance_contract": "Il contratto selezionato non si applica a questo asset."})


class AssetHeaderTool(models.Model):
    """Pulsanti strumento nella barra header dell'inventario asset (campana, widget, cloud)."""

    TOOL_AVVISI = "avvisi"
    TOOL_WIDGET = "widget"
    TOOL_SYNC = "sync"

    code = models.CharField(max_length=40, unique=True)
    label = models.CharField(max_length=120)
    description = models.CharField(max_length=255, blank=True, default="")
    is_active = models.BooleanField(default=True, help_text="Se disattivo, il pulsante non appare a nessuno.")
    admin_only = models.BooleanField(
        default=False,
        help_text="Se attivo, visibile solo agli amministratori asset. Altrimenti visibile a tutti gli utenti autenticati.",
    )
    sort_order = models.IntegerField(default=100)

    class Meta:
        ordering = ["sort_order", "code"]

    def __str__(self) -> str:
        return f"{self.label} ({self.code})"


class AssetDashboardConfig(models.Model):
    """Configurazione widget dashboard per utente nel modulo Assets."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="asset_dashboard_config",
    )
    # Lista ordinata di codici widget abilitati (JSON array di stringhe)
    enabled_widgets = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Configurazione dashboard asset"
        verbose_name_plural = "Configurazioni dashboard asset"

    def __str__(self) -> str:
        return f"DashboardConfig [{self.user}]"

    # Widget disponibili con ordine di default
    DEFAULT_WIDGETS: list[str] = [
        "totale_asset",
        "asset_in_uso",
        "asset_in_riparazione",
        "scadenze_scadute",
        "scadenze_30gg",
        "scadenze_90gg",
        "wo_aperte",
        "wo_chiuse_mese",
        "verifiche_scadute",
        "verifiche_30gg",
        "asset_per_stato",
        "asset_per_categoria",
    ]

    def get_enabled_widgets(self) -> list[str]:
        saved = self.enabled_widgets
        if not saved or not isinstance(saved, list):
            return list(self.DEFAULT_WIDGETS)
        # Mantieni solo widget validi nell'ordine salvato, aggiungi nuovi in coda
        valid = set(self.DEFAULT_WIDGETS)
        result = [w for w in saved if w in valid]
        for w in self.DEFAULT_WIDGETS:
            if w not in result:
                result.append(w)
        return result


class AssetMaintenanceBudget(models.Model):
    """Budget annuale di manutenzione per categoria asset (AS3)."""

    asset_category = models.ForeignKey(
        AssetCategory,
        on_delete=models.CASCADE,
        related_name="maintenance_budgets",
    )
    year = models.PositiveSmallIntegerField(db_index=True)
    budget_eur = models.DecimalField(max_digits=12, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("asset_category", "year")]
        ordering = ["-year", "asset_category"]
        verbose_name = "Budget manutenzione categoria"
        verbose_name_plural = "Budget manutenzione categoria"

    def __str__(self) -> str:
        return f"Budget {self.asset_category} — {self.year}: €{self.budget_eur}"


# ---------------------------------------------------------------------------
# Nuovo dominio manutenzione: Piano -> Applicazione -> Occorrenza -> OdL
#
# Fonte canonica della scadenza concreta = MaintenanceOccurrence.
# Fonte del calcolo della prossima occorrenza = MaintenancePlanAssignment
# (ricorrenza + ancoraggio) + ultimo completamento registrato sull'occorrenza.
# Nessun altro modello deve tenere un "next_due" con logica propria.
# ---------------------------------------------------------------------------


class AssetGroup(models.Model):
    """Gruppo operativo di asset (TORNI, DMG MORI, MACCHINE REPARTO 1...).

    ``AssetCategory`` non basta: un asset ha una sola categoria, mentre lo stesso
    asset deve poter appartenere a piu' gruppi logici (famiglia costruttiva,
    reparto, criticita').
    """

    code = models.SlugField(max_length=80, unique=True)
    label = models.CharField(max_length=120)
    description = models.TextField(blank=True, default="")
    assets = models.ManyToManyField(
        Asset,
        through="AssetGroupMembership",
        related_name="asset_groups",
        blank=True,
    )
    sort_order = models.IntegerField(default=100)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "label", "id"]
        verbose_name = "Gruppo asset"
        verbose_name_plural = "Gruppi asset"

    def __str__(self) -> str:
        return self.label

    def clean(self):
        self.label = (self.label or "").strip()
        self.description = (self.description or "").strip()
        if not self.label:
            raise ValidationError({"label": "Inserisci il nome del gruppo."})
        if not self.code:
            self.code = slugify(self.label)[:80]


class AssetGroupMembership(models.Model):
    group = models.ForeignKey(AssetGroup, on_delete=models.CASCADE, related_name="memberships")
    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="group_memberships")
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="asset_group_memberships_created",
    )

    class Meta:
        ordering = ["group__sort_order", "asset__name", "id"]
        verbose_name = "Appartenenza a gruppo asset"
        verbose_name_plural = "Appartenenze a gruppi asset"
        constraints = [
            models.UniqueConstraint(fields=["group", "asset"], name="uniq_asset_group_membership"),
        ]

    def __str__(self) -> str:
        return f"{self.group.label} - {getattr(self.asset, 'asset_tag', self.asset_id)}"


class MaintenancePlanAssignment(models.Model):
    """Applicazione di un Piano: *dove* si applica e *con che tempi*.

    La periodicita' non appartiene al Piano: lo stesso Piano puo' valere su gruppi
    diversi con periodicita' diverse. La precedenza e' ASSET > GRUPPO > CATEGORIA;
    due applicazioni dello stesso livello con tempi diversi non vengono risolte
    d'ufficio, generano un conflitto visibile (vedi services/maintenance_domain).
    """

    TARGET_ASSET = "ASSET"
    TARGET_GROUP = "GROUP"
    TARGET_CATEGORY = "CATEGORY"
    TARGET_CHOICES = [
        (TARGET_ASSET, "Asset specifico"),
        (TARGET_GROUP, "Gruppo asset"),
        (TARGET_CATEGORY, "Categoria asset"),
    ]

    FREQ_DAYS = "DAYS"
    FREQ_WEEKS = "WEEKS"
    FREQ_MONTHS = "MONTHS"
    FREQ_YEARS = "YEARS"
    FREQUENCY_CHOICES = [
        (FREQ_DAYS, "Giorni"),
        (FREQ_WEEKS, "Settimane"),
        (FREQ_MONTHS, "Mesi"),
        (FREQ_YEARS, "Anni"),
    ]

    ANCHOR_FROM_COMPLETION = "FROM_COMPLETION"
    ANCHOR_FIXED_CALENDAR = "FIXED_CALENDAR"
    ANCHOR_CHOICES = [
        (ANCHOR_FROM_COMPLETION, "Dalla data di esecuzione"),
        (ANCHOR_FIXED_CALENDAR, "Dalla scadenza teorica"),
    ]

    TRIGGER_CALENDAR = "CALENDAR"
    TRIGGER_METER = "METER"
    TRIGGER_CHOICES = [
        (TRIGGER_CALENDAR, "A calendario"),
        (TRIGGER_METER, "A contatore"),
    ]

    plan = models.ForeignKey(
        "MaintenanceInterventionTemplate",
        on_delete=models.PROTECT,
        related_name="assignments",
    )
    target_type = models.CharField(max_length=16, choices=TARGET_CHOICES, db_index=True)
    asset = models.ForeignKey(
        Asset,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="maintenance_plan_assignments",
    )
    asset_group = models.ForeignKey(
        AssetGroup,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="maintenance_plan_assignments",
    )
    asset_category = models.ForeignKey(
        AssetCategory,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="maintenance_plan_assignments",
    )

    # --- Ricorrenza (solo calendario: niente ore/km/cicli) --------------------
    frequency = models.CharField(max_length=10, choices=FREQUENCY_CHOICES, default=FREQ_DAYS)
    interval = models.PositiveSmallIntegerField(
        default=1,
        help_text="Ogni quante unita' di frequenza si ripete (es. 3 mesi = MONTHS/3).",
    )
    weekday = models.SmallIntegerField(
        null=True,
        blank=True,
        help_text="0=lunedi ... 6=domenica. Usato per ricorrenze tipo 'primo lunedi del mese'.",
    )
    week_of_month = models.SmallIntegerField(
        null=True,
        blank=True,
        help_text="1..4 = prima..quarta settimana, -1 = ultima. Va usato con weekday.",
    )
    day_of_month = models.SmallIntegerField(
        null=True,
        blank=True,
        help_text="1..31 giorno fisso del mese, -1 = ultimo giorno del mese.",
    )
    month_of_year = models.SmallIntegerField(
        null=True,
        blank=True,
        help_text="1..12: mese fisso per le ricorrenze annuali (es. 31 dicembre).",
    )

    warning_days = models.PositiveIntegerField(
        default=30,
        help_text="Giorni di preavviso: da quando la scadenza diventa visibile e pianificabile.",
    )
    schedule_anchor = models.CharField(
        max_length=20,
        choices=ANCHOR_CHOICES,
        blank=True,
        default="",
        help_text="Vuoto = eredita dal Piano (ordinaria: dalla esecuzione, amministrativa: dalla scadenza teorica).",
    )
    first_due_date = models.DateField(
        null=True,
        blank=True,
        db_index=True,
        help_text="Prima scadenza quando non esiste ancora storico per l'asset.",
    )

    # --- Override opzionali sui default del Piano -----------------------------
    execution_mode = models.CharField(
        max_length=20,
        choices=[("INTERNAL", "Interna"), ("EXTERNAL", "Esterna (ditta terza)")],
        blank=True,
        default="",
        help_text="Vuoto = eredita dal Piano.",
    )
    supplier = models.ForeignKey(
        "anagrafica.Fornitore",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="maintenance_plan_assignments",
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="maintenance_plan_assignments",
    )

    is_excluded = models.BooleanField(
        default=False,
        db_index=True,
        help_text="Solo per assegnazioni su asset singolo: esclude l'asset dal Piano ereditato dal gruppo.",
    )
    auto_generate = models.BooleanField(
        default=True,
        db_index=True,
        help_text="Genera automaticamente le scadenze quando si entra nella finestra di preavviso.",
    )
    is_active = models.BooleanField(default=True, db_index=True)
    notes = models.TextField(blank=True, default="")
    # --- A contatore: il traguardo e' un valore (ore, km, cicli), non una data ---
    trigger_type = models.CharField(max_length=10, choices=TRIGGER_CHOICES, default=TRIGGER_CALENDAR, db_index=True)
    meter_type = models.CharField(max_length=20, choices=AssetMeter.METER_TYPE_CHOICES, blank=True, default="")
    meter_interval = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True,
        help_text="Ogni quanto (nell'unita' del contatore): es. 500 ore.",
    )
    meter_warning_before = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True,
        help_text="Preavviso nell'unita' del contatore. Vuoto = 10% dell'intervallo.",
    )
    meter_baseline = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True,
        help_text="Valore di partenza: vuoto = valore del contatore alla prima generazione.",
    )
    one_time = models.BooleanField(
        "Una volta sola", default=False,
        help_text="Scadenza unica: dopo la registrazione non ne nasce un'altra.",
    )
    legacy_rule = models.ForeignKey(
        "MaintenanceRule",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="migrated_assignments",
        help_text="Regola di origine, valorizzata dalla migrazione dal vecchio motore.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["plan__sort_order", "plan__label", "target_type", "id"]
        verbose_name = "Applicazione piano di manutenzione"
        verbose_name_plural = "Applicazioni piani di manutenzione"
        constraints = [
            models.UniqueConstraint(
                fields=["plan", "asset"],
                condition=models.Q(target_type="ASSET"),
                name="uniq_plan_assignment_asset",
            ),
            models.UniqueConstraint(
                fields=["plan", "asset_group"],
                condition=models.Q(target_type="GROUP"),
                name="uniq_plan_assignment_group",
            ),
            models.UniqueConstraint(
                fields=["plan", "asset_category"],
                condition=models.Q(target_type="CATEGORY"),
                name="uniq_plan_assignment_category",
            ),
        ]
        indexes = [
            models.Index(fields=["plan", "is_active"], name="idx_plan_assignment_active"),
        ]

    def __str__(self) -> str:
        return f"{getattr(self.plan, 'label', self.plan_id)} -> {self.target_label}"

    @property
    def target_label(self) -> str:
        if self.target_type == self.TARGET_ASSET:
            return getattr(self.asset, "asset_tag", "") or getattr(self.asset, "name", "") or "asset"
        if self.target_type == self.TARGET_GROUP:
            return getattr(self.asset_group, "label", "") or "gruppo"
        return getattr(self.asset_category, "label", "") or "categoria"

    @property
    def specificity(self) -> int:
        """Piu' alto = piu' specifico. ASSET > GRUPPO > CATEGORIA."""
        return {self.TARGET_ASSET: 3, self.TARGET_GROUP: 2, self.TARGET_CATEGORY: 1}.get(self.target_type, 0)

    @property
    def effective_schedule_anchor(self) -> str:
        if self.schedule_anchor:
            return self.schedule_anchor
        return getattr(self.plan, "default_schedule_anchor", self.ANCHOR_FROM_COMPLETION)

    @property
    def effective_execution_mode(self) -> str:
        return self.execution_mode or getattr(self.plan, "execution_mode", "INTERNAL")

    @property
    def effective_supplier(self):
        return self.supplier or getattr(self.plan, "default_supplier", None)

    @property
    def effective_assignee(self):
        return self.assigned_to or getattr(self.plan, "default_assignee", None)

    def clean(self):
        self.notes = (self.notes or "").strip()
        if not self.plan_id:
            raise ValidationError({"plan": "Seleziona un piano di manutenzione."})

        targets = {
            self.TARGET_ASSET: self.asset_id,
            self.TARGET_GROUP: self.asset_group_id,
            self.TARGET_CATEGORY: self.asset_category_id,
        }
        if self.target_type not in targets:
            raise ValidationError({"target_type": "Indica su cosa si applica il piano."})
        if not targets[self.target_type]:
            field = {
                self.TARGET_ASSET: "asset",
                self.TARGET_GROUP: "asset_group",
                self.TARGET_CATEGORY: "asset_category",
            }[self.target_type]
            raise ValidationError({field: "Seleziona il bersaglio dell'assegnazione."})
        # Un'applicazione ha un solo bersaglio: gli altri restano vuoti.
        for target_type, value in targets.items():
            if target_type != self.target_type and value:
                raise ValidationError(
                    {"target_type": "L'assegnazione puo' avere un solo bersaglio (asset, gruppo o categoria)."}
                )

        if self.is_excluded and self.target_type != self.TARGET_ASSET:
            raise ValidationError({"is_excluded": "L'esclusione vale solo per un asset specifico."})

        if self.trigger_type == self.TRIGGER_METER:
            # A contatore i campi del calendario non servono: il traguardo e' un valore.
            if not self.meter_type:
                raise ValidationError({"meter_type": "Scegli il contatore (ore, km, cicli...)."})
            if self.meter_interval is None or self.meter_interval <= 0:
                raise ValidationError({"meter_interval": "L'intervallo del contatore deve essere maggiore di zero."})
            if self.meter_warning_before is not None and self.meter_warning_before < 0:
                raise ValidationError({"meter_warning_before": "Il preavviso non puo' essere negativo."})
            return

        if not self.is_excluded:
            from .services.recurrence import validate_recurrence_fields

            validate_recurrence_fields(self)

    @property
    def is_meter_based(self) -> bool:
        return self.trigger_type == self.TRIGGER_METER

    @property
    def effective_meter_warning(self):
        if self.meter_warning_before is not None:
            return self.meter_warning_before
        if self.meter_interval is None:
            return Decimal("0")
        return (self.meter_interval / Decimal("10")).quantize(Decimal("0.01"))

    def recurrence_label(self) -> str:
        from .services.recurrence import describe_recurrence

        return "Una volta sola" if self.one_time else describe_recurrence(self)


class MaintenanceOccurrence(models.Model):
    """Una singola manutenzione dovuta su un singolo asset entro una data.

    E' la fonte canonica della scadenza: esiste indipendentemente dall'OdL, cosi'
    togliere un asset da un OdL non cancella la manutenzione, e un OdL massivo
    puo' raccogliere piu' occorrenze senza perdere la scadenza di ciascun asset.
    """

    STATUS_OPEN = "OPEN"
    STATUS_DONE = "DONE"
    STATUS_CANCELED = "CANCELED"
    STATUS_CHOICES = [
        (STATUS_OPEN, "Aperta"),
        (STATUS_DONE, "Eseguita"),
        (STATUS_CANCELED, "Annullata"),
    ]

    SOURCE_SCHEDULER = "SCHEDULER"
    SOURCE_MANUAL = "MANUAL"
    SOURCE_MIGRATION = "MIGRATION"
    SOURCE_IMPORT = "IMPORT"
    SOURCE_CHOICES = [
        (SOURCE_SCHEDULER, "Generata dallo scheduler"),
        (SOURCE_MANUAL, "Creata a mano"),
        (SOURCE_MIGRATION, "Migrata dal vecchio motore"),
        (SOURCE_IMPORT, "Importata"),
    ]

    # Stati visuali derivati (non persistiti): vedi services/maintenance_domain.
    VIEW_OVERDUE = "overdue"
    VIEW_DUE_SOON = "due_soon"
    VIEW_TO_PLAN = "to_plan"
    VIEW_PLANNED = "planned"
    VIEW_IN_PROGRESS = "in_progress"
    VIEW_WAITING = "waiting"
    VIEW_EXECUTED = "executed"
    VIEW_REPORT_MISSING = "report_missing"
    VIEW_COMPLETED = "completed"
    VIEW_CANCELED = "canceled"

    plan = models.ForeignKey(
        "MaintenanceInterventionTemplate",
        on_delete=models.PROTECT,
        related_name="occurrences",
    )
    assignment = models.ForeignKey(
        MaintenancePlanAssignment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="occurrences",
    )
    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="maintenance_occurrences")

    due_date = models.DateField(db_index=True)
    warning_days = models.PositiveIntegerField(default=30)
    schedule_anchor = models.CharField(
        max_length=20,
        choices=MaintenancePlanAssignment.ANCHOR_CHOICES,
        default=MaintenancePlanAssignment.ANCHOR_FROM_COMPLETION,
    )
    previous_due_date = models.DateField(
        null=True,
        blank=True,
        help_text="Scadenza teorica da cui questa occorrenza deriva (serve all'ancoraggio a calendario).",
    )

    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=STATUS_OPEN, db_index=True)
    work_order = models.ForeignKey(
        WorkOrder,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="occurrences",
    )
    execution_day = models.ForeignKey(
        WorkOrderExecutionDay,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="occurrences",
    )

    completed_on = models.DateField(null=True, blank=True, db_index=True)
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="completed_maintenance_occurrences",
    )
    completion_notes = models.TextField(blank=True, default="")
    downtime_minutes = models.PositiveIntegerField(
        default=0,
        help_text="Fermo macchina imputato a questo asset (l'OdL massivo non basta: serve il dato per asset).",
    )

    # --- Dati dell'esecuzione che prima stavano solo nelle scadenze amministrative
    cost_eur = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    duration_minutes = models.PositiveIntegerField(default=0)
    reference_code = models.CharField(max_length=120, blank=True, default="", help_text="Numero del documento rilasciato.")
    document_issued_on = models.DateField(null=True, blank=True)

    # --- Manutenzione esterna: eseguito != praticamente completo --------------
    supplier = models.ForeignKey(
        "anagrafica.Fornitore",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="maintenance_occurrences",
    )
    appointment_date = models.DateField(null=True, blank=True)
    appointment_notes = models.CharField(max_length=255, blank=True, default="")
    report_received_at = models.DateField(
        null=True,
        blank=True,
        help_text="Data di arrivo del rapporto del fornitore (puo' essere posteriore all'esecuzione).",
    )

    # --- Rinvio: la data operativa (due_date) si sposta, la scadenza originale resta
    original_due_date = models.DateField(
        null=True,
        blank=True,
        help_text="Scadenza originale prima del primo rinvio. Vuota = mai rinviata.",
    )

    cancel_reason = models.CharField(max_length=255, blank=True, default="")
    # A contatore: il traguardo e il valore letto all'esecuzione. ``due_date`` resta
    # (le liste ordinano per data) ed e' una stima dal consumo medio.
    is_meter_based = models.BooleanField(default=False, db_index=True)
    due_meter_value = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    meter_value_at_completion = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    meter_due_estimated = models.BooleanField(
        default=True,
        help_text="False quando la data non si e' potuta stimare (storico insufficiente o lettura vecchia).",
    )
    source = models.CharField(max_length=12, choices=SOURCE_CHOICES, default=SOURCE_SCHEDULER, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def is_postponed(self) -> bool:
        return bool(self.original_due_date) and self.original_due_date != self.due_date

    @property
    def scheduled_due_date(self):
        """Scadenza da piano, indipendente dai rinvii."""
        return self.original_due_date or self.due_date

    class Meta:
        ordering = ["due_date", "asset__name", "id"]
        verbose_name = "Occorrenza di manutenzione"
        verbose_name_plural = "Occorrenze di manutenzione"
        constraints = [
            models.UniqueConstraint(
                fields=["plan", "asset", "due_date"],
                name="uniq_maintenance_occurrence",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "due_date"], name="idx_occurrence_status_due"),
            models.Index(fields=["asset", "due_date"], name="idx_occurrence_asset_due"),
            models.Index(fields=["plan", "due_date"], name="idx_occurrence_plan_due"),
        ]

    def __str__(self) -> str:
        asset_label = getattr(self.asset, "asset_tag", self.asset_id)
        return f"{getattr(self.plan, 'label', self.plan_id)} - {asset_label} ({self.due_date:%d-%m-%Y})"

    @property
    def warning_date(self):
        if not self.due_date:
            return None
        return self.due_date - timedelta(days=int(self.warning_days or 0))

    @property
    def is_administrative(self) -> bool:
        return bool(getattr(self.plan, "is_administrative", False))

    @property
    def attachment_required(self) -> bool:
        return bool(getattr(self.plan, "attachment_required", False))

    @property
    def is_external(self) -> bool:
        if self.assignment_id and self.assignment:
            assegnazione = self.assignment
            if assegnazione.execution_mode:
                return assegnazione.execution_mode == "EXTERNAL"
            if assegnazione.plan_id == self.plan_id:
                # Stesso piano della scadenza, già caricato: prima ``assignment.plan``
                # costava una query per scadenza (quadro manutenzione: ~300 per pagina).
                return getattr(self.plan, "execution_mode", "INTERNAL") == "EXTERNAL"
            return assegnazione.effective_execution_mode == "EXTERNAL"
        return getattr(self.plan, "execution_mode", "") == "EXTERNAL"

    @property
    def has_attachment(self) -> bool:
        return occurrence_has_attachments(self)

    @property
    def quick_complete_block_reason(self) -> str:
        """Perche' questa manutenzione NON si puo' registrare con «Fatta oggi» ("" = si puo').

        Un tap registra oggi, senza note e senza documento: vale solo per le
        manutenzioni aperte, interne e senza rapporto obbligatorio.
        """
        if self.status != self.STATUS_OPEN:
            return "non e' piu' aperta"
        if self.attachment_required:
            return "richiede il documento allegato"
        if self.is_external:
            return "e' affidata a un fornitore esterno"
        if self.is_meter_based:
            return "e' a contatore: serve il valore letto"
        return ""

    @property
    def quick_complete_allowed(self) -> bool:
        return not self.quick_complete_block_reason

    @property
    def meter_for_completion(self):
        """Contatore dell'asset su cui si misura questa scadenza (solo a contatore)."""
        if not self.is_meter_based or not self.assignment_id or self.assignment is None:
            return None
        meter_type = self.assignment.meter_type
        if not meter_type:
            return None
        return AssetMeter.objects.filter(asset_id=self.asset_id, meter_type=meter_type).first()

    def days_until_due(self, reference_date=None) -> int | None:
        if not self.due_date:
            return None
        return (self.due_date - (reference_date or timezone.localdate())).days


class MaintenanceOccurrencePostponement(models.Model):
    """Storico dei rinvii di un'occorrenza: ogni rinvio resta tracciato.

    Il rinvio sposta solo la data operativa: alla chiusura la scadenza successiva
    riparte dalla data di esecuzione effettiva, qualunque sia il numero di rinvii.
    """

    occurrence = models.ForeignKey(
        MaintenanceOccurrence,
        on_delete=models.CASCADE,
        related_name="postponements",
    )
    from_date = models.DateField()
    to_date = models.DateField()
    reason = models.CharField(max_length=255, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="maintenance_postponements",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "Rinvio manutenzione"
        verbose_name_plural = "Rinvii manutenzione"

    def __str__(self) -> str:
        return f"Rinvio<{self.occurrence_id}: {self.from_date} -> {self.to_date}>"


def occurrence_has_attachments(occurrence) -> bool:
    """True se l'occorrenza ha almeno un allegato.

    ``attachments.exists()`` va sempre a DB e ignora il ``prefetch_related``
    delle liste: in "Da fare" e nello Scadenzario era una query per riga. Se gli
    allegati sono gia' prefetchati si legge la cache; altrimenti si interroga il DB.
    """
    cache = getattr(occurrence, "_prefetched_objects_cache", None) or {}
    if "attachments" in cache:
        return bool(occurrence.attachments.all())
    return occurrence.attachments.exists()


def _occurrence_attachment_upload_to(instance, filename: str) -> str:
    occurrence = getattr(instance, "occurrence", None)
    asset = getattr(occurrence, "asset", None) if occurrence else None
    asset_tag = getattr(asset, "asset_tag", "") or "asset-tmp"
    suffix = Path(filename or "").suffix.lower()[:20]
    stem = slugify(Path(filename or "").stem)[:80] or "allegato"
    stamp = timezone.now().strftime("%Y%m%d_%H%M%S")
    token = uuid.uuid4().hex[:8]
    return (
        f"assets_maintenance_occurrences/{asset_tag}/"
        f"{instance.occurrence_id or 'tmp'}/{stamp}_{token}_{stem}{suffix}"
    )


class MaintenanceOccurrenceAttachment(models.Model):
    """Rapporto/documento della singola occorrenza.

    Separato dagli allegati dell'OdL perche' su un OdL massivo il rapporto e' per
    asset, e perche' una scadenza amministrativa si chiude col documento anche
    senza passare da un OdL.
    """

    occurrence = models.ForeignKey(
        MaintenanceOccurrence,
        on_delete=models.CASCADE,
        related_name="attachments",
    )
    file = models.FileField(
        upload_to=_occurrence_attachment_upload_to,
        storage=PrivateAssetAdministrativeDeadlineStorage(),
    )
    original_name = models.CharField(max_length=255, blank=True, default="")
    notes = models.CharField(max_length=255, blank=True, default="")
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="maintenance_occurrence_attachments_uploaded",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "Allegato occorrenza"
        verbose_name_plural = "Allegati occorrenze"

    def __str__(self) -> str:
        name = self.original_name or Path(self.file.name).name
        return f"OccAttachment<{self.occurrence_id}:{name}>"

    def save(self, *args, **kwargs):
        if not self.original_name and self.file:
            self.original_name = Path(self.file.name).name[:255]
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        storage = self.file.storage if self.file else None
        file_name = self.file.name if self.file else ""
        super().delete(*args, **kwargs)
        if storage and file_name and storage.exists(file_name):
            storage.delete(file_name)


# ---------------------------------------------------------------------------
# Verifiche periodiche sugli impianti (Manutenzione > Verifiche periodiche)
# ---------------------------------------------------------------------------
#
# Verifiche su un IMPIANTO intero (illuminazione di emergenza, quadri elettrici,
# impianto di terra, antincendio...), non sul singolo asset: quelle restano in
# ``AssetAdministrativeDeadline``. Nulla a che vedere con ``PeriodicVerification``
# (legacy, "Manutenzioni periodiche"): prefisso ``PeriodicCheck`` apposta.
# Vedi docs/ai/VERIFICHE_PERIODICHE.md.


class PeriodicCheckSystem(models.Model):
    """Impianto verificato periodicamente (es. "Impianto elettrico")."""

    name = models.CharField(max_length=120, unique=True)
    description = models.CharField(max_length=255, blank=True, default="")
    # WorkOrder.asset e' obbligatorio: gli OdL nati da una verifica partono da qui.
    asset = models.ForeignKey(
        Asset,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="periodic_check_systems",
        help_text="Asset principale dell'impianto: e' quello che compare nelle scadenze.",
    )
    # Un impianto copre piu' asset (es. antincendio: estintori, idranti, centralina).
    assets = models.ManyToManyField(Asset, blank=True, related_name="impianti", verbose_name="Altri asset dell'impianto")
    # Tutti gli asset della categoria fanno parte dell'impianto: quelli nuovi entrano da soli.
    asset_category = models.ForeignKey(
        "AssetCategory", on_delete=models.SET_NULL, null=True, blank=True, related_name="impianti",
        verbose_name="Categoria di asset",
    )
    # Piante di servizio da mostrare per questo impianto (es. estintori, impianto gas).
    piante = models.ManyToManyField("PlantLayout", blank=True, related_name="impianti", verbose_name="Piante dell'impianto")
    sort_order = models.PositiveIntegerField(default=100)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "name", "id"]
        verbose_name = "Impianto (verifiche periodiche)"
        verbose_name_plural = "Impianti (verifiche periodiche)"

    def __str__(self) -> str:
        return self.name


def _periodic_system_document_upload_to(instance, filename: str) -> str:
    suffix = Path(filename or "").suffix.lower()[:20]
    stem = slugify(Path(filename or "").stem)[:80] or "documento"
    return f"assets_periodic_checks/impianto-{instance.system_id or 'tmp'}/{uuid.uuid4().hex[:12]}_{stem}{suffix}"


class PeriodicCheckSystemDocument(models.Model):
    """Fascicolo dell'impianto: progetto, dichiarazione di conformita', denuncia, libretto..."""

    system = models.ForeignKey(PeriodicCheckSystem, on_delete=models.CASCADE, related_name="documents")
    title = models.CharField(max_length=200)
    file = models.FileField(upload_to=_periodic_system_document_upload_to, storage=PrivatePeriodicCheckStorage())
    original_name = models.CharField(max_length=255, blank=True, default="")
    issued_on = models.DateField(null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True, db_index=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["title", "-id"]
        verbose_name = "Documento impianto"
        verbose_name_plural = "Documenti impianto"

    def __str__(self) -> str:
        return self.title

    def delete(self, *args, **kwargs):
        storage, nome = self.file.storage, self.file.name
        super().delete(*args, **kwargs)
        if nome and storage.exists(nome):
            storage.delete(nome)


class PeriodicCheckCategory(models.Model):
    """Categoria trasversale agli impianti (es. "Antincendio", "Elettrico", "Di legge"),
    per filtrare e raggruppare l'elenco delle verifiche."""

    COLOR_CHOICES = [
        ("blue", "Blu"),
        ("red", "Rosso"),
        ("orange", "Arancio"),
        ("green", "Verde"),
        ("purple", "Viola"),
        ("teal", "Petrolio"),
        ("slate", "Grigio"),
    ]

    name = models.CharField(max_length=80, unique=True)
    description = models.CharField(max_length=255, blank=True, default="")
    color = models.CharField(max_length=12, choices=COLOR_CHOICES, default="blue")
    sort_order = models.PositiveIntegerField(default=100)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "name", "id"]
        verbose_name = "Categoria (verifiche periodiche)"
        verbose_name_plural = "Categorie (verifiche periodiche)"

    def __str__(self) -> str:
        return self.name


class AssetFieldHistory(models.Model):
    """Storico per campo di stato, assegnazione e rete (PROMPT 06 - C).

    Una riga per campo cambiato: chi, quando, prima/dopo e da quale via (form,
    import, job...). Scritta solo da ``services/storico_asset.py`` nella stessa
    transazione della modifica. Tabella unica e generica (non tabelle per dominio):
    i campi tracciati sono pochi ed eterogenei e la timeline e la vista "com'era
    alla data X" interrogano un solo indice ``(asset, cambiato_il)``.

    ``endpoint_id`` non e' una FK: lo storico deve sopravvivere all'eliminazione
    del punto rete (la riga "eliminato" e' proprio quella che lo racconta).
    """

    FONTE_FORM = "form"
    FONTE_BULK = "bulk"
    FONTE_IMPORT = "import"
    FONTE_ADMIN = "admin"
    FONTE_API = "api"
    FONTE_JOB = "job"
    FONTE_BASELINE = "baseline"
    FONTE_RETE = "rete"
    FONTE_CHOICES = [
        (FONTE_FORM, "Utente (scheda)"),
        (FONTE_BULK, "Modifica in blocco"),
        (FONTE_IMPORT, "Import"),
        (FONTE_ADMIN, "Amministrazione"),
        (FONTE_API, "Integrazione"),
        (FONTE_JOB, "Job automatico"),
        (FONTE_BASELINE, "Stato iniziale"),
        (FONTE_RETE, "Rilevato in rete"),
    ]

    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="field_history")
    campo = models.CharField(max_length=40, db_index=True)
    endpoint_id = models.IntegerField(null=True, blank=True)
    endpoint_label = models.CharField(max_length=255, blank=True, default="")
    valore_prima = models.TextField(blank=True, default="")
    valore_dopo = models.TextField(blank=True, default="")
    fonte = models.CharField(max_length=16, choices=FONTE_CHOICES, db_index=True)
    autore = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    autore_display = models.CharField(max_length=200, blank=True, default="")
    dettaglio = models.CharField(max_length=255, blank=True, default="")
    cambiato_il = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-cambiato_il", "-id"]
        indexes = [
            models.Index(fields=["asset", "cambiato_il"], name="assets_hist_asset_when"),
            models.Index(fields=["asset", "campo", "cambiato_il"], name="assets_hist_asset_field"),
        ]
        verbose_name = "Storico campo asset"
        verbose_name_plural = "Storico campi asset"

    def __str__(self) -> str:
        return f"{self.asset_id} {self.campo}: {self.valore_prima!r} -> {self.valore_dopo!r}"


class AssetSavedReport(models.Model):
    """Report del catalogo con filtri salvati, personale o condiviso, con invio pianificato.

    L'invio email (job ``invia_report_pianificati``) parte solo verso destinatari che,
    al momento dell'invio, hanno ancora accesso alla pagina del report.
    """

    FREQ_NONE = ""
    FREQ_DAILY = "DAILY"
    FREQ_WEEKLY = "WEEKLY"
    FREQ_MONTHLY = "MONTHLY"
    FREQ_CHOICES = [
        (FREQ_NONE, "Nessun invio"),
        (FREQ_DAILY, "Ogni giorno"),
        (FREQ_WEEKLY, "Ogni settimana"),
        (FREQ_MONTHLY, "Ogni mese"),
    ]
    FORMAT_XLSX = "xlsx"
    FORMAT_PDF = "pdf"
    FORMAT_CHOICES = [(FORMAT_XLSX, "Excel"), (FORMAT_PDF, "PDF")]

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="asset_saved_reports")
    report_code = models.CharField(max_length=60, db_index=True)
    nome = models.CharField(max_length=120)
    filtri = models.JSONField(default=dict, blank=True)
    condiviso = models.BooleanField(default=False, db_index=True)
    frequenza = models.CharField(max_length=10, choices=FREQ_CHOICES, default=FREQ_NONE, blank=True)
    formato = models.CharField(max_length=4, choices=FORMAT_CHOICES, default=FORMAT_XLSX)
    destinatari = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="+")
    prossimo_invio = models.DateTimeField(null=True, blank=True, db_index=True)
    ultimo_invio = models.DateTimeField(null=True, blank=True)
    ultimo_esito = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nome", "id"]
        verbose_name = "Report asset salvato"
        verbose_name_plural = "Report asset salvati"

    def __str__(self) -> str:
        return self.nome


PERIODIC_FREQUENCY_LABELS = {
    1: "Mensile",
    2: "Bimestrale",
    3: "Trimestrale",
    4: "Quadrimestrale",
    6: "Semestrale",
    12: "Annuale",
    24: "Biennale",
    36: "Triennale",
    48: "Quadriennale",
    60: "Quinquennale",
}


DEFAULT_POINT_CATEGORIES = "Non funzionante" + chr(10) + "Bassa autonomia"


class PeriodicCheckType(models.Model):
    """Tipo di verifica di un impianto: cosa, ogni quanto, chi, come si registra."""

    METHOD_CHECKLIST = "CHECKLIST"
    METHOD_REPORT = "REPORT"
    METHOD_LAYOUT = "LAYOUT"
    METHOD_MEASURES = "MEASURES"
    METHOD_CHOICES = [
        (METHOD_CHECKLIST, "Checklist a voci"),
        (METHOD_REPORT, "Verbale / rapporto esterno"),
        (METHOD_LAYOUT, "Planimetria a punti"),
        (METHOD_MEASURES, "Misure per punto"),
    ]

    system = models.ForeignKey(PeriodicCheckSystem, on_delete=models.PROTECT, related_name="check_types")
    category = models.ForeignKey(
        PeriodicCheckCategory,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="check_types",
    )
    name = models.CharField(max_length=200)
    reference_code = models.CharField(
        max_length=40, blank=True, default="", help_text="Codice del fornitore o interno (es. 005)."
    )
    method = models.CharField(max_length=20, choices=METHOD_CHOICES, default=METHOD_REPORT)
    frequency_months = models.PositiveSmallIntegerField(default=12)
    warning_days = models.PositiveSmallIntegerField(default=30)
    supplier = models.ForeignKey(
        "anagrafica.Fornitore",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="periodic_check_types",
    )
    executor_label = models.CharField(
        max_length=120, blank=True, default="", help_text="Chi esegue, se non e' un fornitore in anagrafica."
    )
    legal_reference = models.CharField(max_length=200, blank=True, default="")
    # Verifica che adempie una scadenza amministrativa dell'asset (es. verifica SAT):
    # registrandola, la scadenza si rinnova da sola con la stessa data.
    administrative_deadline = models.ForeignKey(
        "AssetAdministrativeDeadline",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="periodic_check_types",
        verbose_name="Scadenza amministrativa collegata",
    )
    instructions = models.TextField(blank=True, default="")
    # Cartella d'archivio dei documenti (solo riferimento, per l'import dello storico).
    archive_folder = models.CharField(max_length=255, blank=True, default="")
    # Metodo planimetria: cosa puo' avere un punto segnalato, una per riga. La prima
    # e' il segno a evidenziatore, la seconda il cerchio a penna (legenda del foglio).
    point_categories = models.TextField(blank=True, default=DEFAULT_POINT_CATEGORIES)
    next_due_date = models.DateField(null=True, blank=True, db_index=True)
    sort_order = models.PositiveIntegerField(default=100)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["system__sort_order", "system__name", "sort_order", "name", "id"]
        verbose_name = "Tipo di verifica periodica"
        verbose_name_plural = "Tipi di verifica periodica"
        constraints = [
            models.UniqueConstraint(fields=["system", "name"], name="uniq_periodic_check_type_system_name"),
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def frequency_label(self) -> str:
        return PERIODIC_FREQUENCY_LABELS.get(self.frequency_months, f"Ogni {self.frequency_months} mesi")

    @property
    def performer_label(self) -> str:
        if self.supplier_id:
            return str(self.supplier)
        return self.executor_label

    def next_due_from(self, performed_on):
        return _add_months(performed_on, self.frequency_months)

    @property
    def category_list(self) -> list[str]:
        return [c.strip() for c in (self.point_categories or "").splitlines() if c.strip()] or ["Segnalato"]

    @property
    def active_layout(self):
        return self.layouts.filter(is_active=True).order_by("-version").first()


class PeriodicCheckItem(models.Model):
    """Voce di checklist di un tipo di verifica (metodo checklist)."""

    check_type = models.ForeignKey(PeriodicCheckType, on_delete=models.CASCADE, related_name="items")
    label = models.CharField(max_length=200)
    sort_order = models.PositiveIntegerField(default=100)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["sort_order", "id"]
        verbose_name = "Voce di checklist (verifica periodica)"
        verbose_name_plural = "Voci di checklist (verifiche periodiche)"

    def __str__(self) -> str:
        return self.label


class PeriodicCheckSession(models.Model):
    """Una verifica eseguita (un rapportino, un verbale, una checklist compilata)."""

    OUTCOME_OK = "OK"
    OUTCOME_REMARKS = "REMARKS"
    OUTCOME_KO = "KO"
    OUTCOME_ARCHIVE = "ARCHIVE"
    OUTCOME_CHOICES = [
        (OUTCOME_OK, "Conforme"),
        (OUTCOME_REMARKS, "Conforme con rilievi"),
        (OUTCOME_KO, "Non conforme"),
        (OUTCOME_ARCHIVE, "Storico"),
    ]
    STATUS_ISSUED = "ISSUED"
    STATUS_DRAFT = "DRAFT"
    STATUS_CONFIRMED = "CONFIRMED"
    STATUS_CHOICES = [
        (STATUS_ISSUED, "Foglio stampato, in attesa della scansione"),
        (STATUS_DRAFT, "Da confermare"),
        (STATUS_CONFIRMED, "Confermata"),
    ]
    SOURCE_MANUAL = "MANUAL"
    SOURCE_IMPORT = "IMPORT"
    SOURCE_PARSER = "PARSER"
    SOURCE_CHOICES = [
        (SOURCE_MANUAL, "Inserita a mano"),
        (SOURCE_IMPORT, "Importata dallo storico"),
        (SOURCE_PARSER, "Foglio del portale"),
    ]

    check_type = models.ForeignKey(PeriodicCheckType, on_delete=models.PROTECT, related_name="sessions")
    performed_on = models.DateField(db_index=True)
    technician = models.CharField(max_length=120, blank=True, default="")
    supplier = models.ForeignKey(
        "anagrafica.Fornitore",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="periodic_check_sessions",
    )
    outcome = models.CharField(max_length=10, choices=OUTCOME_CHOICES, default=OUTCOME_OK, db_index=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_CONFIRMED, db_index=True)
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES, default=SOURCE_MANUAL)
    notes = models.TextField(blank=True, default="")
    next_due_date = models.DateField(null=True, blank=True)
    # Import idempotente: percorso relativo del documento d'origine ("" = inserita a mano).
    import_key = models.CharField(max_length=255, blank=True, default="")
    # Foglio stampato dal portale: il QR porta questo token, la scansione torna qui.
    sheet_token = models.CharField(max_length=16, blank=True, default="", db_index=True)
    layout = models.ForeignKey(
        "PeriodicCheckLayout", on_delete=models.PROTECT, null=True, blank=True, related_name="sessions"
    )
    # Esito della lettura automatica (allineamento, segni trovati): per chi conferma.
    reading = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="periodic_check_sessions_created",
    )
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="periodic_check_sessions_confirmed",
    )
    confirmed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-performed_on", "-id"]
        verbose_name = "Verifica periodica eseguita"
        verbose_name_plural = "Verifiche periodiche eseguite"
        constraints = [
            models.UniqueConstraint(
                fields=["import_key"],
                condition=models.Q(import_key__gt=""),
                name="uniq_periodic_check_session_import_key",
            ),
            models.UniqueConstraint(
                fields=["sheet_token"],
                condition=models.Q(sheet_token__gt=""),
                name="uniq_periodic_check_session_sheet_token",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.check_type} - {self.performed_on:%d/%m/%Y}"

    @property
    def is_confirmed(self) -> bool:
        return self.status == self.STATUS_CONFIRMED


class PeriodicCheckResult(models.Model):
    """Esito di una voce di checklist o di un rilievo/prescrizione del verbale."""

    KIND_ITEM = "ITEM"
    KIND_REMARK = "REMARK"
    KIND_POINT = "POINT"
    KIND_MEASURE = "MEASURE"
    KIND_CHOICES = [
        (KIND_ITEM, "Voce di checklist"),
        (KIND_REMARK, "Rilievo / prescrizione"),
        (KIND_POINT, "Punto della planimetria"),
        (KIND_MEASURE, "Punto misurato"),
    ]
    RESULT_OK = "OK"
    RESULT_KO = "KO"
    RESULT_NA = "NA"
    RESULT_CHOICES = [(RESULT_OK, "OK"), (RESULT_KO, "Non OK"), (RESULT_NA, "Non applicabile")]

    session = models.ForeignKey(PeriodicCheckSession, on_delete=models.CASCADE, related_name="results")
    item = models.ForeignKey(
        PeriodicCheckItem, on_delete=models.SET_NULL, null=True, blank=True, related_name="results"
    )
    kind = models.CharField(max_length=10, choices=KIND_CHOICES, default=KIND_ITEM)
    point = models.ForeignKey(
        "PeriodicCheckPoint", on_delete=models.PROTECT, null=True, blank=True, related_name="results"
    )
    category = models.CharField(max_length=60, blank=True, default="")
    # Metodo misure: valori per grandezza, {"<id grandezza>": 12.4}; vuoto per gli altri metodi.
    values = models.JSONField(default=dict, blank=True)
    label = models.CharField(max_length=255)
    result = models.CharField(max_length=4, choices=RESULT_CHOICES, default=RESULT_OK)
    note = models.CharField(max_length=500, blank=True, default="")
    work_order = models.ForeignKey(
        WorkOrder, on_delete=models.SET_NULL, null=True, blank=True, related_name="periodic_check_results"
    )
    sort_order = models.PositiveIntegerField(default=100)

    class Meta:
        ordering = ["sort_order", "id"]
        verbose_name = "Esito verifica periodica"
        verbose_name_plural = "Esiti verifiche periodiche"

    def __str__(self) -> str:
        return f"{self.label}: {self.result}"


def _periodic_check_attachment_upload_to(instance, filename: str) -> str:
    suffix = Path(filename or "").suffix.lower()[:20]
    stem = slugify(Path(filename or "").stem)[:80] or "documento"
    stamp = timezone.now().strftime("%Y%m%d_%H%M%S")
    token = uuid.uuid4().hex[:8]
    session_id = getattr(instance, "session_id", None) or "tmp"
    return f"assets_periodic_checks/{session_id}/{stamp}_{token}_{stem}{suffix}"


class PeriodicCheckAttachment(models.Model):
    """Rapportino, verbale o checklist firmata di una verifica."""

    session = models.ForeignKey(PeriodicCheckSession, on_delete=models.CASCADE, related_name="attachments")
    file = models.FileField(upload_to=_periodic_check_attachment_upload_to, storage=PrivatePeriodicCheckStorage())
    original_name = models.CharField(max_length=255, blank=True, default="")
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="periodic_check_attachments_uploaded",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["created_at", "id"]
        verbose_name = "Allegato verifica periodica"
        verbose_name_plural = "Allegati verifiche periodiche"

    def __str__(self) -> str:
        return self.original_name or Path(self.file.name).name

    def save(self, *args, **kwargs):
        if not self.original_name and self.file:
            self.original_name = Path(self.file.name).name[:255]
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        storage = self.file.storage if self.file else None
        file_name = self.file.name if self.file else ""
        super().delete(*args, **kwargs)
        if storage and file_name and storage.exists(file_name):
            storage.delete(file_name)


def _periodic_layout_upload_to(instance, filename: str) -> str:
    suffix = Path(filename or "").suffix.lower()[:10] or ".pdf"
    token = uuid.uuid4().hex[:8]
    return f"assets_periodic_layouts/{instance.check_type_id or 'tmp'}/v{instance.version}_{token}{suffix}"


class PeriodicCheckLayout(models.Model):
    """Planimetria di riferimento (PDF vettoriale) di un tipo di verifica, con versioni.

    Ogni verifica ricorda con quale versione e' stata stampata e letta: se la
    planimetria cambia, le verifiche passate restano leggibili."""

    check_type = models.ForeignKey(PeriodicCheckType, on_delete=models.CASCADE, related_name="layouts")
    version = models.PositiveIntegerField(default=1)
    source_pdf = models.FileField(upload_to=_periodic_layout_upload_to, storage=PrivatePeriodicCheckStorage())
    original_name = models.CharField(max_length=255, blank=True, default="")
    page_index = models.PositiveSmallIntegerField(default=0)
    # Zone della planimetria coperte sul foglio e ignorate nella lettura (es. il vecchio
    # cartiglio "non funzionanti / bassa autonomia"): [[x0, y0, x1, y1], ...] in punti PDF.
    exclude_areas = models.JSONField(default=list, blank=True)
    # Posizione sulla pianta principale: {"base": id, "matrice": [...], "punteggio": 0.8, "base_immagine": "..."}
    allineamento = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    notes = models.CharField(max_length=255, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["check_type_id", "-version"]
        verbose_name = "Planimetria di verifica periodica"
        verbose_name_plural = "Planimetrie di verifica periodica"
        constraints = [
            models.UniqueConstraint(fields=["check_type", "version"], name="uniq_periodic_layout_type_version"),
        ]

    def __str__(self) -> str:
        return f"{self.check_type} - v{self.version}"


class PeriodicCheckPoint(models.Model):
    """Punto numerato di una planimetria (plafoniera 22, differenziale D12...)."""

    layout = models.ForeignKey(PeriodicCheckLayout, on_delete=models.CASCADE, related_name="points")
    code = models.CharField(max_length=20)
    x = models.FloatField()
    y = models.FloatField()
    label_x = models.FloatField(null=True, blank=True)
    label_y = models.FloatField(null=True, blank=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "id"]
        verbose_name = "Punto di planimetria"
        verbose_name_plural = "Punti di planimetria"
        constraints = [
            models.UniqueConstraint(fields=["layout", "code"], name="uniq_periodic_point_layout_code"),
        ]

    def __str__(self) -> str:
        return self.code


class PeriodicCheckIntakeConfig(models.Model):
    """Riga unica (pk=1): cartella di rete dove lo scanner deposita i fogli di verifica.

    Stesso schema dell'acquisizione dei fogli firme della formazione
    (``anagrafica.TrainingScanIntakeConfig``): il QR dice a quale verifica appartiene
    il foglio, il lavoro periodico legge e allega da solo. La conferma dei punti
    resta sempre umana: l'acquisizione porta la verifica a «da confermare».
    """

    CARTELLA_DEFAULT = r"\\pclogsys\PortaleNovicrom\scansioni\verifiche"

    attiva = models.BooleanField(
        default=False,
        help_text="Se spenta, il lavoro periodico non guarda la cartella. Il caricamento "
                  "dalla pagina della verifica funziona comunque.",
    )
    cartella = models.CharField(
        max_length=500, blank=True, default=CARTELLA_DEFAULT,
        help_text="Percorso UNC della cartella dove lo scanner salva i fogli. Deve essere "
                  "raggiungibile dall'utente con cui gira il portale: una lettera di unita' "
                  "mappata non e' visibile a un servizio.",
    )
    sposta_elaborati = models.BooleanField(
        default=True,
        help_text="Sposta i file letti in «elaborati» e quelli non riusciti in «errori»: la "
                  "cartella resta pulita e nulla viene riletto due volte.",
    )
    max_file_per_giro = models.PositiveIntegerField(
        default=25, help_text="Quanti file al massimo a ogni passaggio (un arretrato non blocca il lavoro).",
    )
    ultima_esecuzione = models.DateTimeField(null=True, blank=True)
    ultimo_esito = models.TextField(blank=True, default="")

    class Meta:
        verbose_name = "Acquisizione fogli di verifica da cartella"
        verbose_name_plural = "Acquisizione fogli di verifica da cartella"

    def __str__(self) -> str:
        return "Acquisizione fogli di verifica" + ("" if self.attiva else " (spenta)")

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


def _periodic_intake_upload_to(instance, filename: str) -> str:
    suffix = Path(filename or "").suffix.lower()[:10] or ".pdf"
    stamp = timezone.now().strftime("%Y%m%d_%H%M%S")
    return f"assets_periodic_intake/{stamp}_{uuid.uuid4().hex[:8]}{suffix}"


class PeriodicCheckIntakeLog(models.Model):
    """Registro delle scansioni arrivate dalla cartella (o caricate da smistare).

    Una riga per foglio (pagina). Le scansioni non associate restano qui, con il
    file, finche' qualcuno non le assegna a una verifica: nulla si perde."""

    OUTCOME_READ = "READ"
    OUTCOME_UNMATCHED = "UNMATCHED"
    OUTCOME_ERROR = "ERROR"
    OUTCOME_ASSIGNED = "ASSIGNED"
    OUTCOME_DISCARDED = "DISCARDED"
    OUTCOME_CHOICES = [
        (OUTCOME_READ, "Letto e associato"),
        (OUTCOME_UNMATCHED, "Da smistare"),
        (OUTCOME_ERROR, "Errore di lettura"),
        (OUTCOME_ASSIGNED, "Associato a mano"),
        (OUTCOME_DISCARDED, "Scartato"),
    ]

    received_at = models.DateTimeField(default=timezone.now, db_index=True)
    file_name = models.CharField(max_length=255)
    page = models.PositiveSmallIntegerField(default=1)
    source = models.CharField(max_length=20, default="CARTELLA")
    outcome = models.CharField(max_length=10, choices=OUTCOME_CHOICES, db_index=True)
    message = models.CharField(max_length=500, blank=True, default="")
    token = models.CharField(max_length=16, blank=True, default="")
    session = models.ForeignKey(
        PeriodicCheckSession, on_delete=models.SET_NULL, null=True, blank=True, related_name="intake_logs"
    )
    # Copia del foglio, solo per quelli da smistare: senza, non si potrebbe associarli dopo.
    scan = models.FileField(upload_to=_periodic_intake_upload_to, storage=PrivatePeriodicCheckStorage(), blank=True)
    handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    handled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-received_at", "-id"]
        verbose_name = "Scansione di verifica ricevuta"
        verbose_name_plural = "Scansioni di verifica ricevute"

    def __str__(self) -> str:
        return f"{self.file_name} p.{self.page} ({self.get_outcome_display()})"



class PeriodicCheckMeasureField(models.Model):
    """Grandezza misurata in una verifica a misure (colonna della griglia).

    Le righe sono le voci del tipo (``PeriodicCheckItem``: «Pacco 1 · Batteria 5»),
    le colonne queste grandezze, con unita' e soglie facoltative: un valore fuori
    soglia rende la riga un rilievo non conforme."""

    check_type = models.ForeignKey(PeriodicCheckType, on_delete=models.CASCADE, related_name="measure_fields")
    label = models.CharField(max_length=80)
    unit = models.CharField(max_length=15, blank=True, default="")
    min_value = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    max_value = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    sort_order = models.PositiveIntegerField(default=100)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["sort_order", "id"]
        verbose_name = "Grandezza misurata (verifica periodica)"
        verbose_name_plural = "Grandezze misurate (verifiche periodiche)"

    def __str__(self) -> str:
        return f"{self.label} ({self.unit})" if self.unit else self.label

    @property
    def range_label(self) -> str:
        def fmt(value):
            return f"{value.normalize():f}".replace(".", ",")

        if self.min_value is not None and self.max_value is not None:
            return f"{fmt(self.min_value)}–{fmt(self.max_value)}"
        if self.min_value is not None:
            return f"≥ {fmt(self.min_value)}"
        if self.max_value is not None:
            return f"≤ {fmt(self.max_value)}"
        return ""

    @property
    def range_text(self) -> str:
        """Soglia in parole, per il foglio stampato (i font base del PDF non hanno ≥ ≤)."""
        def fmt(value):
            return f"{value.normalize():f}".replace(".", ",")

        parts = []
        if self.min_value is not None:
            parts.append(f"min {fmt(self.min_value)}")
        if self.max_value is not None:
            parts.append(f"max {fmt(self.max_value)}")
        return " ".join(parts)

    def is_out_of_range(self, value) -> bool:
        if value is None:
            return False
        value = Decimal(str(value))
        return (self.min_value is not None and value < self.min_value) or (
            self.max_value is not None and value > self.max_value
        )


class DispositivoIntune(models.Model):
    """Un PC/dispositivo gestito da Microsoft Intune, letto ogni giorno da Graph.

    Istantanea in sola lettura (``assets.services.intune``): la fonte resta Intune.
    Il collegamento all'asset si conferma dalla riconciliazione dispositivi IT,
    come per SNMP, MFC e SOC. ``problemi`` sono i codici aperti (non cifrato, non
    conforme, non sincronizza) e ``problemi_dal`` quando l'insieme è cambiato:
    gli avvisi IT notificano solo i problemi nuovi.
    """

    PROBLEMA_NON_CIFRATO = "non_cifrato"
    PROBLEMA_NON_CONFORME = "non_conforme"
    PROBLEMA_NON_SINCRONIZZA = "non_sincronizza"
    PROBLEMI_LABEL = {
        PROBLEMA_NON_CIFRATO: "disco non cifrato (BitLocker)",
        PROBLEMA_NON_CONFORME: "non conforme ai criteri Intune",
        PROBLEMA_NON_SINCRONIZZA: "non si sincronizza con Intune",
    }

    intune_id = models.CharField(max_length=64, unique=True)
    nome = models.CharField(max_length=200, blank=True, default="")
    seriale = models.CharField(max_length=120, blank=True, default="", db_index=True)
    produttore = models.CharField(max_length=120, blank=True, default="")
    modello = models.CharField(max_length=120, blank=True, default="")
    sistema = models.CharField(max_length=60, blank=True, default="")
    versione_sistema = models.CharField(max_length=60, blank=True, default="")
    conformita = models.CharField(max_length=30, blank=True, default="")
    cifrato = models.BooleanField(null=True, blank=True)
    ultima_sync = models.DateTimeField(null=True, blank=True)
    registrato_il = models.DateTimeField(null=True, blank=True)
    utente_upn = models.CharField(max_length=200, blank=True, default="")
    utente_nome = models.CharField(max_length=200, blank=True, default="")
    ram_bytes = models.BigIntegerField(null=True, blank=True)
    disco_totale_bytes = models.BigIntegerField(null=True, blank=True)
    disco_libero_bytes = models.BigIntegerField(null=True, blank=True)
    mac_wifi = models.CharField(max_length=32, blank=True, default="")
    mac_ethernet = models.CharField(max_length=32, blank=True, default="")
    entra_device_id = models.CharField(
        max_length=64, blank=True, default="", db_index=True,
        help_text="ID del dispositivo in Entra (azureADDeviceId): resta lo stesso finché Windows non viene reinstallato.")
    seriale_precedente = models.CharField(
        max_length=120, blank=True, default="",
        help_text="Seriale che lo stesso dispositivo Intune aveva prima: cambia se il disco passa su un'altra macchina.")
    seriale_cambiato_il = models.DateTimeField(null=True, blank=True)
    nome_precedente = models.CharField(
        max_length=200, blank=True, default="",
        help_text="Nome che lo stesso dispositivo Intune aveva prima: il PC è stato rinominato.")
    rinominato_il = models.DateTimeField(null=True, blank=True)
    presente = models.BooleanField(default=True, help_text="Ancora presente in Intune all'ultima lettura.")
    problemi = models.JSONField(default=list, blank=True)
    problemi_dal = models.DateTimeField(null=True, blank=True)
    non_conforme_dal = models.DateTimeField(null=True, blank=True, help_text="Da quando Intune lo vede non conforme ai criteri.")
    asset = models.ForeignKey(Asset, null=True, blank=True, on_delete=models.SET_NULL, related_name="dispositivi_intune")
    aggiornato_il = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "Dispositivo Intune"
        verbose_name_plural = "Dispositivi Intune"

    def __str__(self) -> str:
        return self.nome or self.seriale or self.intune_id

    @property
    def problemi_label(self) -> list[str]:
        return [self.PROBLEMI_LABEL.get(p, p) for p in (self.problemi or [])]

    @staticmethod
    def _gb(valore):
        if not valore:
            return ""
        gb = valore / 1024 ** 3
        return f"{gb:.0f} GB" if gb >= 10 else f"{gb:.1f} GB".replace(".", ",")

    @property
    def ram_label(self) -> str:
        return self._gb(self.ram_bytes)

    @property
    def disco_label(self) -> str:
        return self._gb(self.disco_totale_bytes)

    @property
    def disco_libero_label(self) -> str:
        return self._gb(self.disco_libero_bytes)

    @property
    def disco_usato_pct(self) -> int | None:
        if not self.disco_totale_bytes or self.disco_libero_bytes is None:
            return None
        return max(0, min(100, round(100 - self.disco_libero_bytes * 100 / self.disco_totale_bytes)))


class AmbitoDhcp(models.Model):
    """Un ambito (scope) IPv4 di un server DHCP Windows, letto da ``assets.services.rete_windows``.

    Istantanea in sola lettura: la fonte resta il server DHCP. ``presente`` falso =
    l'ambito non c'era più all'ultima lettura di quel server.
    """

    server = models.CharField(max_length=120)
    scope_id = models.CharField(max_length=45)
    nome = models.CharField(max_length=200, blank=True, default="")
    maschera = models.CharField(max_length=45, blank=True, default="")
    inizio = models.CharField(max_length=45, blank=True, default="")
    fine = models.CharField(max_length=45, blank=True, default="")
    stato = models.CharField(max_length=30, blank=True, default="")
    durata_lease_ore = models.FloatField(null=True, blank=True)
    in_uso = models.PositiveIntegerField(default=0)
    liberi = models.PositiveIntegerField(default=0)
    percentuale_uso = models.FloatField(null=True, blank=True)
    presente = models.BooleanField(default=True)
    letto_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["server", "scope_id"]
        constraints = [models.UniqueConstraint(fields=["server", "scope_id"], name="uniq_ambito_dhcp")]
        verbose_name = "Ambito DHCP"
        verbose_name_plural = "Ambiti DHCP"

    def __str__(self) -> str:
        return f"{self.scope_id} {self.nome}".strip()


class IndirizzoRete(models.Model):
    """Un indirizzo IPv4 visto dal DHCP (lease o prenotazione) e/o dal DNS di Windows Server.

    Una riga per IP. Il collegamento all'asset non è automatico: ``asset_proposto`` è
    la proposta dell'abbinatore unico (MAC, IP, nome), confermata dalla
    riconciliazione dispositivi IT come per SNMP, SOC e Intune.
    """

    TIPO_LEASE = "lease"
    TIPO_PRENOTAZIONE = "prenotazione"
    TIPO_DNS = "dns"
    TIPO_CHOICES = [
        (TIPO_LEASE, "Indirizzo dinamico (DHCP)"),
        (TIPO_PRENOTAZIONE, "Prenotazione DHCP"),
        (TIPO_DNS, "Solo nel DNS"),
    ]

    ip = models.CharField(max_length=45, unique=True)
    mac = models.CharField(max_length=17, blank=True, default="", db_index=True)
    tipo = models.CharField(max_length=20, choices=TIPO_CHOICES, default=TIPO_LEASE)
    nome_dhcp = models.CharField(max_length=255, blank=True, default="")
    stato_dhcp = models.CharField(max_length=40, blank=True, default="")
    scadenza_lease = models.DateTimeField(null=True, blank=True)
    server_dhcp = models.CharField(max_length=120, blank=True, default="")
    ambito = models.ForeignKey(AmbitoDhcp, null=True, blank=True, on_delete=models.SET_NULL, related_name="indirizzi")
    nel_dhcp = models.BooleanField(default=False)
    nomi_dns = models.JSONField(default=list, blank=True)
    dns_statico = models.BooleanField(default=False)
    dns_aggiornato_il = models.DateTimeField(null=True, blank=True)
    nel_dns = models.BooleanField(default=False)
    prima_vista = models.DateTimeField(null=True, blank=True)
    ultima_vista = models.DateTimeField(null=True, blank=True)
    asset = models.ForeignKey(Asset, null=True, blank=True, on_delete=models.SET_NULL, related_name="indirizzi_rete")
    asset_proposto = models.ForeignKey(Asset, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    motivo_proposta = models.CharField(max_length=60, blank=True, default="")
    aggiornato_il = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["ip"]
        verbose_name = "Indirizzo di rete"
        verbose_name_plural = "Indirizzi di rete"

    def __str__(self) -> str:
        return f"{self.ip} {self.nome}".strip()

    @property
    def presente(self) -> bool:
        return self.nel_dhcp or self.nel_dns

    @property
    def nome(self) -> str:
        return self.nome_dhcp or (self.nomi_dns[0] if self.nomi_dns else "")

    @staticmethod
    def _corto(nome: str) -> str:
        return str(nome or "").split(".", 1)[0].strip().casefold()

    @property
    def nome_diverso(self) -> bool:
        """Il DHCP e il DNS danno a questo IP nomi diversi (record DNS rimasto da un altro PC)."""
        if not (self.nel_dhcp and self.nome_dhcp and self.nomi_dns):
            return False
        return self._corto(self.nome_dhcp) not in {self._corto(n) for n in self.nomi_dns}


class MacRete(models.Model):
    """Un MAC visto almeno una volta nel DHCP: serve a riconoscere i dispositivi nuovi in rete.

    ``IndirizzoRete`` è per IP e perde il MAC quando l'IP passa a un altro dispositivo:
    qui resta la memoria di ogni MAC. ``segnalato_il`` = evento «dispositivo sconosciuto
    nuovo in rete» già mandato al SOC (mai più di uno per MAC).
    """

    mac = models.CharField(max_length=17, unique=True)
    prima_vista = models.DateTimeField()
    ultima_vista = models.DateTimeField()
    ultimo_ip = models.CharField(max_length=45, blank=True, default="")
    ultimo_nome = models.CharField(max_length=255, blank=True, default="")
    segnalato_il = models.DateTimeField(null=True, blank=True)
    # Presenza sugli switch (porte d'accesso), aggiornata a ogni lettura della tabella MAC
    # (``assets.services.rete_presenze.aggiorna``): «In rete adesso», cambi di porta, spariti.
    prima_vista_switch = models.DateTimeField(null=True, blank=True)
    visto_switch_il = models.DateTimeField(null=True, blank=True, db_index=True)
    switch_nome = models.CharField(max_length=100, blank=True, default="")
    porta = models.CharField(max_length=120, blank=True, default="")
    vlan = models.PositiveIntegerField(null=True, blank=True)
    porta_precedente = models.CharField(max_length=230, blank=True, default="")
    cambiato_porta_il = models.DateTimeField(null=True, blank=True)
    # «Che cos'è» corretto a mano (codice di ``rete_presenze.TIPI``): vince sul riconoscimento automatico.
    tipo_manuale = models.CharField(max_length=20, blank=True, default="")
    tipo_corretto_da = models.CharField(max_length=150, blank=True, default="")
    # Segnalazioni SOC già mandate (una per situazione): VLAN fuori posto e stesso MAC su due porte.
    fuori_vlan_segnalato = models.CharField(max_length=40, blank=True, default="")
    doppio_segnalato_il = models.DateTimeField(null=True, blank=True)
    # IP letto dalla tabella ARP degli switch (IP fissi di macchine e telecamere, che il DHCP non conosce).
    ip_arp = models.CharField(max_length=45, blank=True, default="", db_index=True)
    ip_arp_il = models.DateTimeField(null=True, blank=True)
    # Cambio di porta in attesa della seconda lettura: diventa uno spostamento solo se confermato
    # (un PC che passa avanti e indietro fra dock e presa non fa rumore).
    cambio_da = models.CharField(max_length=230, blank=True, default="")
    cambio_da_vlan = models.PositiveIntegerField(null=True, blank=True)
    cambio_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-prima_vista"]
        verbose_name = "MAC visto in rete"
        verbose_name_plural = "MAC visti in rete"

    def __str__(self) -> str:
        return self.mac


class MacPresenzaGiorno(models.Model):
    """Un dispositivo, un giorno: in quali ore era sulle porte degli switch, su quali porte e VLAN.

    Scritto da ``assets.services.rete_presenze.aggiorna`` a ogni lettura della tabella MAC; tenuto
    30 giorni. Serve lo «Storico 7 giorni» della scheda dispositivo (SOC › Rete e VPN).
    """

    mac = models.CharField(max_length=17)
    giorno = models.DateField()
    ore = models.PositiveIntegerField(default=0, help_text="Ore (ora locale) in cui era in rete: bit 0 = 00-01 … bit 23 = 23-24.")
    porte = models.JSONField(default=list, blank=True, help_text="«switch porta» viste nel giorno, al massimo 5.")
    vlan = models.JSONField(default=list, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["mac", "giorno"], name="assets_macpresenza_mac_giorno")]
        indexes = [models.Index(fields=["giorno"], name="assets_macpres_giorno")]
        verbose_name = "Presenza in rete per giorno"
        verbose_name_plural = "Presenze in rete per giorno"

    def __str__(self) -> str:
        return f"{self.mac} {self.giorno}"


class LetturaRete(models.Model):
    """Una lettura della tabella MAC degli switch: quanti collegati e sconosciuti (andamento in «In rete adesso»)."""

    quando = models.DateTimeField(unique=True)
    collegati = models.PositiveIntegerField(default=0)
    sconosciuti = models.PositiveIntegerField(default=0)
    switch_letti = models.PositiveSmallIntegerField(default=0)
    switch_totali = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["-quando"]
        verbose_name = "Lettura degli switch"
        verbose_name_plural = "Letture degli switch"

    def __str__(self) -> str:
        return f"{self.quando:%d/%m %H:%M} · {self.collegati}"


class SpostamentoRete(models.Model):
    """Uno spostamento visto dagli switch: il MAC è passato da una porta a un'altra (confermato da due letture).

    Scritto da ``rete_presenze.aggiorna``; tenuto ``GIORNI_SPOSTAMENTI`` (2 anni). ``asset`` = asset del MAC
    al momento dello spostamento (resta anche se poi il MAC cambia asset).
    """

    TIPO_SPOSTATO = "spostato"
    TIPO_RICOMPARSO = "ricomparso"
    TIPO_CHOICES = [(TIPO_SPOSTATO, "Spostato"), (TIPO_RICOMPARSO, "Ricomparso altrove")]

    mac = models.CharField(max_length=17, db_index=True)
    asset = models.ForeignKey(Asset, on_delete=models.SET_NULL, null=True, blank=True, related_name="spostamenti_rete")
    tipo = models.CharField(max_length=12, choices=TIPO_CHOICES, default=TIPO_SPOSTATO)
    da = models.CharField(max_length=230, blank=True, default="")
    a = models.CharField(max_length=230, blank=True, default="")
    vlan_da = models.PositiveIntegerField(null=True, blank=True)
    vlan_a = models.PositiveIntegerField(null=True, blank=True)
    visto_il = models.DateTimeField(help_text="Prima lettura nel posto nuovo.")
    confermato_il = models.DateTimeField(db_index=True)

    class Meta:
        ordering = ["-confermato_il"]
        indexes = [models.Index(fields=["asset", "confermato_il"], name="assets_spost_asset_quando")]
        verbose_name = "Spostamento in rete"
        verbose_name_plural = "Spostamenti in rete"

    def __str__(self) -> str:
        return f"{self.mac} {self.da} → {self.a}"


class ReteGiorno(models.Model):
    """Riassunto di un giorno di letture degli switch: per i report mensili e annuali di SOC › Rete e VPN.

    Scritto da ``rete_presenze.riassumi_giorno`` a ogni lettura (il giorno in corso si aggiorna); tenuto
    ``GIORNI_RIASSUNTO`` (13 mesi), mentre letture e presenze per MAC durano 30 giorni. Solo conteggi:
    nessun MAC né orario di una persona.
    """

    giorno = models.DateField(unique=True)
    letture = models.PositiveIntegerField(default=0)
    collegati_max = models.PositiveIntegerField(default=0)
    collegati_medi = models.PositiveIntegerField(default=0)
    sconosciuti_max = models.PositiveIntegerField(default=0)
    dispositivi = models.PositiveIntegerField(default=0, help_text="Dispositivi diversi visti nel giorno.")
    spostamenti = models.PositiveIntegerField(default=0)
    switch_letti_min = models.PositiveSmallIntegerField(default=0)
    switch_totali = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["-giorno"]
        verbose_name = "Riassunto giornaliero della rete"
        verbose_name_plural = "Riassunti giornalieri della rete"

    def __str__(self) -> str:
        return f"{self.giorno} · max {self.collegati_max}"


class RackRete(models.Model):
    """Un rack (armadio di rete): raggruppa gli switch che contiene e i loro punti rete.

    ``prefisso_porte`` vale per tutti i suoi switch che non ne hanno uno proprio (es. "A0"
    per le porte A0.1.37, A0.2.5…); ``prefisso_patch`` riconosce il rack dalla porta del
    patch panel (es. "Q0" per Q0.89) quando lo switch non è noto. Logica in
    ``services/rete_switch.py``.
    """

    codice = models.CharField(max_length=20, unique=True, verbose_name="Codice")
    nome = models.CharField(max_length=120, verbose_name="Nome")
    ubicazione = models.CharField(max_length=200, blank=True, default="", verbose_name="Ubicazione")
    prefisso_porte = models.CharField(max_length=20, blank=True, default="", db_index=True,
                                      verbose_name="Prefisso porte switch")
    prefisso_patch = models.CharField(max_length=20, blank=True, default="", verbose_name="Prefisso patch panel")
    note = models.TextField(blank=True, default="")
    aggiornato_il = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["codice"]
        verbose_name = "Rack di rete"
        verbose_name_plural = "Rack di rete"

    def __str__(self) -> str:
        return f"{self.codice} — {self.nome}"


class CollegamentoMTConnect(models.Model):
    """Una macchina CNC collegata al portale per lo stato reale, in sola lettura.

    Due fonti: ``collector_opcua`` = il collector OPC UA dell'officina (``django_app/assets/collector_cnc``)
    invia stato e allarmi a ``/api/assets/contatori/ingest/stato/`` e i contatori all'ingest
    dei contatori; ``mtconnect`` = ogni 2 minuti lo schedule ``mtconnect_poll`` legge ``/current``
    dall'agent MTConnect e aggiorna
    lo stato (in lavoro, pronta, ferma, in allarme, spenta, non raggiungibile), il
    programma, i pezzi e gli allarmi attivi. Le ore di lavoro e i pezzi, se l'agent li
    espone, avanzano i contatori dell'asset scelti qui (``record_meter_reading``, fonte
    MTConnect) per differenza tra due letture: un contatore azzerato sulla CNC non fa mai
    scendere quello del portale.
    """

    # Stati con le parole dell'officina (le stesse del collector e di DMG MORI Messenger).
    STATO_IN_LAVORO = "in_lavoro"
    STATO_SETUP = "setup"
    STATO_PRONTA = "pronta"
    STATO_FERMA = "ferma"
    STATO_ALLARME = "allarme"
    STATO_EMERGENZA = "emergenza"
    STATO_SPENTA = "spenta"
    STATO_NON_RAGGIUNGIBILE = "non_raggiungibile"
    STATO_NON_LEGGIBILE = "non_leggibile"
    STATO_MAI = "mai"
    STATO_CHOICES = [
        (STATO_IN_LAVORO, "In lavoro"),
        (STATO_SETUP, "Lavoro MDI/manuale"),
        (STATO_PRONTA, "Ferma"),
        (STATO_FERMA, "Interrotta"),
        (STATO_ALLARME, "In allarme"),
        (STATO_EMERGENZA, "Emergenza"),
        (STATO_SPENTA, "Offline"),
        (STATO_NON_RAGGIUNGIBILE, "Non raggiungibile"),
        (STATO_NON_LEGGIBILE, "Non leggibile"),
        (STATO_MAI, "Mai letta"),
    ]
    FONTE_MTCONNECT = "mtconnect"
    FONTE_COLLECTOR = "collector_opcua"
    FONTE_CHOICES = [(FONTE_MTCONNECT, "Agent MTConnect"), (FONTE_COLLECTOR, "Collector OPC UA")]
    # Unità delle ore lette dalla CNC (collector): vuoto = quella del modello dati (umati ore, BasicDataSet secondi).
    UNITA_ORE_CHOICES = [("", "Automatica (dal modello dati)"), ("h", "Ore"), ("min", "Minuti"), ("s", "Secondi")]

    asset = models.OneToOneField(Asset, on_delete=models.CASCADE, related_name="mtconnect")
    fonte = models.CharField(max_length=20, choices=FONTE_CHOICES, default=FONTE_MTCONNECT)
    url_agent = models.CharField(max_length=300, blank=True, default="",
                                 help_text="Indirizzo dell'agent MTConnect, es. http://10.0.5.21:5000 (vuoto per il collector)")
    # Dati che il collector OPC UA scarica dal portale (GET /api/assets/contatori/ingest/config/).
    codice = models.CharField(max_length=40, blank=True, default="", help_text="Nome breve della macchina per il collector, es. DM6.")
    opcua_host = models.CharField(max_length=255, blank=True, default="", help_text="IP o nome del server OPC UA della macchina.")
    opcua_porta = models.PositiveIntegerField(default=4840)
    opcua_utente = models.CharField(max_length=120, blank=True, default="")
    opcua_password = models.TextField(blank=True, default="", help_text="Cifrata (secret_box): mai in chiaro nel database.")
    dispositivo = models.CharField(max_length=120, blank=True, default="", help_text="Nome del dispositivo nell'agent; vuoto = il primo.")
    attivo = models.BooleanField(default=True)
    contatore_ore = models.ForeignKey(AssetMeter, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    contatore_pezzi = models.ForeignKey(AssetMeter, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    stato = models.CharField(max_length=20, choices=STATO_CHOICES, default=STATO_MAI)
    stato_dal = models.DateTimeField(null=True, blank=True)
    disponibilita = models.CharField(max_length=30, blank=True, default="")
    esecuzione = models.CharField(max_length=30, blank=True, default="")
    modalita = models.CharField(max_length=30, blank=True, default="")
    emergenza = models.CharField(max_length=30, blank=True, default="")
    programma = models.CharField(max_length=200, blank=True, default="")
    pezzi_grezzo = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    # MTConnect: ore dell'agent; collector: il valore letto dalla CNC prima della conversione in ore.
    ore_grezzo = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    unita_ore = models.CharField(max_length=3, choices=UNITA_ORE_CHOICES, blank=True, default="")
    # Dal collector: matricola nel namespace DMG MORI del server OPC UA e modello dati (umati | bds).
    matricola_opcua = models.CharField(max_length=60, blank=True, default="")
    modello_dati = models.CharField(max_length=20, blank=True, default="")
    # Avviso a ore (non bloccante: niente scadenze né OdL): ogni N ore di lavoro dal valore «da».
    avviso_ore_ogni = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    avviso_ore_da = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    avviso_ore_testo = models.CharField(max_length=120, blank=True, default="")
    # Differenze accumulate e non ancora registrate sui contatori ({"ore": "0.35", "pezzi": "12"}).
    sospesi = models.JSONField(default=dict, blank=True)
    allarmi = models.JSONField(default=list, blank=True)
    letto_il = models.DateTimeField(null=True, blank=True)
    controllato_il = models.DateTimeField(null=True, blank=True)
    errore = models.CharField(max_length=300, blank=True, default="")
    # Collector: chiave dell'ultimo evento di stato applicato («istanza:progressivo»), per scartare i reinvii.
    ultimo_evento = models.CharField(max_length=60, blank=True, default="")
    creato_il = models.DateTimeField(auto_now_add=True)
    aggiornato_il = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["asset__name"]
        verbose_name = "Macchina collegata"
        verbose_name_plural = "Macchine collegate"

    def __str__(self) -> str:
        return f"{self.asset} ← {self.url_agent or self.get_fonte_display()}"


class PeriodoStatoMacchina(models.Model):
    """Da quando a quando una macchina MTConnect è stata in uno stato (``al`` vuoto = in corso)."""

    collegamento = models.ForeignKey(CollegamentoMTConnect, on_delete=models.CASCADE, related_name="periodi")
    stato = models.CharField(max_length=20, choices=CollegamentoMTConnect.STATO_CHOICES)
    dal = models.DateTimeField(db_index=True)
    al = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-dal"]
        indexes = [
            models.Index(fields=["collegamento", "dal"], name="assets_periodo_mtc_idx"),
            # Periodo aperto della macchina («al» vuoto): chiesto da SQL Server in produzione (12/11/2026).
            models.Index(fields=["collegamento", "al"], name="assets_periodo_mtc_al_idx"),
        ]
        verbose_name = "Periodo di stato della macchina"
        verbose_name_plural = "Periodi di stato delle macchine"

    def __str__(self) -> str:
        return f"{self.collegamento_id} {self.stato} dal {self.dal:%d/%m %H:%M}"


class RepartoAssetCollegato(models.Model):
    """Il testo libero del campo «Reparto» di un asset collegato a un reparto o un'area dell'anagrafica.

    Gli asset storici hanno reparti scritti a codice o a mano («LOG», «TNC»,
    «rettifiche», «mag 2»): senza collegamento non rispondono a nessun
    caporeparto. Il collegamento non riscrive gli asset (il testo resta, è
    anche il luogo fisico): dice solo a quale unità appartiene quel testo.
    """

    testo = models.CharField(max_length=120)
    chiave = models.CharField(max_length=120, unique=True, help_text="Testo normalizzato (minuscolo, spazi singoli).")
    reparto = models.ForeignKey(
        "anagrafica.Reparto", null=True, blank=True, on_delete=models.CASCADE, related_name="+",
    )
    area = models.ForeignKey(
        "anagrafica.AreaAziendale", null=True, blank=True, on_delete=models.CASCADE, related_name="+",
    )
    aggiornato_da = models.CharField(max_length=150, blank=True, default="")
    aggiornato_il = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["testo"]
        verbose_name = "Reparto asset collegato"
        verbose_name_plural = "Reparti asset collegati"

    def __str__(self) -> str:
        return f"{self.testo} → {self.area or self.reparto}"


class PropostaFonte(models.Model):
    """Cambio dell'asset suggerito dalle fonti che vedono i dispositivi (Intune, WatchGuard, Active Directory, SNMP).

    Scritta da ``services/proposte_fonti.py`` dopo ogni lettura di Intune, WatchGuard e AD. I casi certi (campo
    vuoto, persona di Intune su un asset senza assegnatario) si applicano da soli e restano qui come «Applicata»,
    con la riga nello storico dell'asset; gli altri aspettano «Conferma» o «Scarta» (coda «Dalle fonti» e scheda
    dell'asset). ``chiave`` = asset, campo, valore attuale e proposto: una proposta scartata non torna per la stessa differenza.
    """

    CAMPO_NOME = "name"
    CAMPO_SERIALE = "serial_number"
    CAMPO_PRODUTTORE = "manufacturer"
    CAMPO_MODELLO = "model"
    CAMPO_ASSEGNATARIO = "assignment_to"
    CAMPO_STATO = "status"
    CAMPO_OS = "os"
    CAMPO_RAM = "ram"
    CAMPO_DISCO = "disco"
    CAMPO_IP = "ip"
    CAMPO_MAC = "mac"
    CREA = "crea"
    CAMPI = [(CAMPO_NOME, "Nome"), (CAMPO_SERIALE, "Seriale"), (CAMPO_PRODUTTORE, "Produttore"),
             (CAMPO_MODELLO, "Modello"), (CAMPO_ASSEGNATARIO, "Assegnatario"), (CAMPO_STATO, "Stato"),
             (CAMPO_OS, "Sistema operativo"), (CAMPO_RAM, "RAM"), (CAMPO_DISCO, "Disco"), (CAMPO_IP, "IP"),
             (CAMPO_MAC, "MAC"), (CREA, "PC da registrare")]
    #: Campi dei dettagli IT (``AssetITDetails``) e del punto rete (``AssetEndpoint``).
    CAMPI_IT = (CAMPO_OS, CAMPO_RAM, CAMPO_DISCO)
    CAMPI_RETE = (CAMPO_IP, CAMPO_MAC)
    #: Mai «applica sempre»: creare un asset e cambiarne lo stato restano decisioni di una persona.
    SENZA_REGOLA = (CREA, CAMPO_STATO)

    APERTA = "aperta"
    APPLICATA = "applicata"
    CONFERMATA = "confermata"
    SCARTATA = "scartata"
    SUPERATA = "superata"
    STATI = [(APERTA, "Da decidere"), (APPLICATA, "Applicata da sola"), (CONFERMATA, "Confermata"),
             (SCARTATA, "Scartata"), (SUPERATA, "Non più valida")]

    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, null=True, blank=True, related_name="proposte_fonti")
    campo = models.CharField(max_length=20, choices=CAMPI, db_index=True)
    valore_attuale = models.CharField(max_length=255, blank=True, default="")
    valore_proposto = models.CharField(max_length=255, blank=True, default="")
    dati = models.JSONField(default=dict, blank=True, help_text="Valore da scrivere (codice stato, persona, dati del PC nuovo).")
    fonte = models.CharField(max_length=60, db_index=True)
    prova = models.CharField(max_length=300, blank=True, default="")
    chiave = models.CharField(max_length=64, unique=True)
    stato = models.CharField(max_length=12, choices=STATI, default=APERTA, db_index=True)
    rilevata_il = models.DateTimeField(default=timezone.now)
    vista_il = models.DateTimeField(default=timezone.now)
    deciso_da = models.CharField(max_length=150, blank=True, default="")
    deciso_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-rilevata_il"]
        verbose_name = "Proposta dalle fonti"
        verbose_name_plural = "Proposte dalle fonti"

    def __str__(self):
        return f"{self.get_campo_display()}: {self.valore_attuale or '—'} → {self.valore_proposto}"


class RegolaFonte(models.Model):
    """Quello che il portale ha imparato dalle scelte su «Dalle fonti» (``services/proposte_fonti.py``).

    - «Applica sempre» (``asset`` vuoto): le proposte di quel campo da quella fonte si applicano da sole, con la riga
      nello storico dell'asset. La crea l'amministratore degli asset; mai per «PC da registrare» e «Stato».
    - «Non chiedere più» (``asset`` valorizzato, ``fonte`` vuota = qualsiasi): quel campo di quell'asset non viene più
      proposto. Nasce da «Scarta e non chiedere più» nella coda o nella scheda dell'asset.
    """

    SEMPRE = "sempre"
    MAI = "mai"
    AZIONI = [(SEMPRE, "Applica sempre"), (MAI, "Non chiedere più")]

    campo = models.CharField(max_length=20, choices=PropostaFonte.CAMPI)
    fonte = models.CharField(max_length=60, blank=True, default="", help_text="Vuota = qualsiasi fonte.")
    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, null=True, blank=True, related_name="regole_fonti")
    azione = models.CharField(max_length=10, choices=AZIONI)
    creata_da = models.CharField(max_length=150, blank=True, default="")
    creata_il = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["azione", "campo", "fonte"]
        verbose_name = "Regola dalle fonti"
        verbose_name_plural = "Regole dalle fonti"
        constraints = [models.UniqueConstraint(fields=["campo", "fonte", "asset"], name="uniq_regola_fonte")]

    def __str__(self):
        dove = f" su {self.asset}" if self.asset_id else ""
        return f"{self.get_azione_display()}: {self.get_campo_display()} da {self.fonte or 'qualsiasi fonte'}{dove}"


class DifettoIgnorato(models.Model):
    """«Va bene così» su «Da sistemare»: quel controllo non segnala più quell'asset (``services/qualita_fonti.py``).

    Serve per i casi voluti (un PC condiviso assegnato a una persona, due PC della stessa persona). Si toglie dalla
    stessa pagina con «Segnala di nuovo»."""

    codice = models.CharField(max_length=40, db_index=True)
    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="difetti_ignorati")
    creato_da = models.CharField(max_length=150, blank=True, default="")
    creato_il = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["codice", "asset_id"]
        verbose_name = "Difetto ignorato"
        verbose_name_plural = "Difetti ignorati"
        constraints = [models.UniqueConstraint(fields=["codice", "asset"], name="uniq_difetto_ignorato")]

    def __str__(self):
        return f"{self.codice} · {self.asset}"

