import hashlib
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from core.private_attachments import PrivateAttachmentStorage


class Severity(models.TextChoices):
    INFO = "info", "Info"
    LOW = "low", "Low"
    MEDIUM = "medium", "Medium"
    WARNING = "warning", "Warning"
    HIGH = "high", "High"
    CRITICAL = "critical", "Critical"


class Status(models.TextChoices):
    NEW = "new", "New"
    OPEN = "open", "Open"
    ACKNOWLEDGED = "acknowledged", "Acknowledged"
    IN_PROGRESS = "in_progress", "In progress"
    SNOOZED = "snoozed", "Snoozed"
    MUTED = "muted", "Muted"
    CLOSED = "closed", "Closed"
    FALSE_POSITIVE = "false_positive", "False positive"
    RESOLVED = "resolved", "Resolved"
    SUPPRESSED = "suppressed", "Suppressed"


class ParseStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    PARSED = "parsed", "Parsed"
    FAILED = "failed", "Failed"
    SKIPPED = "skipped", "Skipped"


class SourceType(models.TextChoices):
    EMAIL = "email", "Email"
    PDF = "pdf", "PDF"
    CSV = "csv", "CSV"
    API = "api", "API"
    MANUAL = "manual", "Manual"


class SettingValueType(models.TextChoices):
    STRING = "string", "String"
    INT = "int", "Integer"
    FLOAT = "float", "Float"
    BOOL = "bool", "Boolean"
    JSON = "json", "JSON"


class ConfigStatus(models.TextChoices):
    OK = "ok", "OK"
    WARNING = "warning", "Warning"
    DISABLED = "disabled", "Disabled"
    MISCONFIGURED = "misconfigured", "Misconfigured"


SCALAR_WRAPPER_KEY = "__scalar__"


class SettingValueField(models.JSONField):
    """JSONField che su SQL Server accetta anche valori semplici.

    mssql-django protegge le colonne JSON con ``CHECK (ISJSON(value) = 1)`` e ISJSON
    accetta solo oggetti e liste: ogni impostazione semplice («NOVICROM HUB», 90, true)
    falliva l'INSERT con errore 547, e autoconfigurazione e Configuration Studio non
    riuscivano a salvare nulla in produzione (SQLite, usato nei test, non ha il vincolo).
    I valori semplici vengono salvati come ``{"__scalar__": valore}`` e restituiti
    svolti: il resto del codice continua a vedere il valore originale.

    ``deconstruct`` dichiara il JSONField standard: nessuna migrazione, colonna invariata.
    """

    def get_prep_value(self, value):
        if not isinstance(value, (dict, list)):
            value = {SCALAR_WRAPPER_KEY: value}
        return super().get_prep_value(value)

    def get_db_prep_save(self, value, connection):
        # JSONField salva None come NULL SQL prima di get_prep_value: la colonna e' NOT NULL.
        if value is None:
            value = {SCALAR_WRAPPER_KEY: None}
        return super().get_db_prep_save(value, connection)

    def from_db_value(self, value, expression, connection):
        value = super().from_db_value(value, expression, connection)
        if isinstance(value, dict) and set(value) == {SCALAR_WRAPPER_KEY}:
            return value[SCALAR_WRAPPER_KEY]
        return value

    def deconstruct(self):
        name, _path, args, kwargs = super().deconstruct()
        return name, "django.db.models.JSONField", args, kwargs


def empty_setting_value():
    return ""


class SecuritySource(models.Model):
    name = models.CharField(max_length=160, unique=True)
    vendor = models.CharField(max_length=120, blank=True)
    source_type = models.CharField(max_length=32, choices=SourceType.choices)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=["source_type", "is_active"]),
        ]

    def __str__(self):
        return self.name


class SecurityCenterSetting(models.Model):
    key = models.CharField(max_length=160, unique=True)
    value = SettingValueField(default=empty_setting_value, blank=True)
    value_type = models.CharField(max_length=16, choices=SettingValueType.choices, default=SettingValueType.STRING)
    category = models.CharField(max_length=80, db_index=True)
    description = models.TextField(blank=True)
    is_secret = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        permissions = [
            ("manage_security_configuration", "Can manage Security Center configuration"),
        ]
        indexes = [
            models.Index(fields=["category", "key"]),
        ]

    def __str__(self):
        return self.key


class SecuritySourceConfig(models.Model):
    FREQUENCY_CHOICES = [
        ("manual", "Manual"),
        ("hourly", "Hourly"),
        ("daily", "Daily"),
        ("weekly", "Weekly"),
        ("monthly", "Monthly"),
    ]

    name = models.CharField(max_length=160, unique=True)
    source_type = models.CharField(max_length=80, db_index=True)
    vendor = models.CharField(max_length=120, blank=True, db_index=True)
    enabled = models.BooleanField(default=True, db_index=True)
    description = models.TextField(blank=True)
    expected_frequency = models.CharField(max_length=24, choices=FREQUENCY_CHOICES, default="daily")
    expected_time_window_start = models.TimeField(null=True, blank=True)
    expected_time_window_end = models.TimeField(null=True, blank=True)
    mailbox_sender_patterns = models.JSONField(default=list, blank=True)
    mailbox_subject_patterns = models.JSONField(default=list, blank=True)
    parser_name = models.CharField(max_length=160, blank=True)
    severity_mapping_json = models.JSONField(default=dict, blank=True)
    metadata_json = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["source_type", "enabled"]),
            models.Index(fields=["vendor", "enabled"]),
        ]

    def __str__(self):
        return self.name


class SecurityParserConfig(models.Model):
    parser_name = models.CharField(max_length=160, unique=True)
    enabled = models.BooleanField(default=True, db_index=True)
    priority = models.PositiveIntegerField(default=100, db_index=True)
    source_type = models.CharField(max_length=80, blank=True, db_index=True)
    input_type = models.CharField(max_length=32, blank=True)
    description = models.TextField(blank=True)
    config_json = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    def __str__(self):
        return self.parser_name


class SecurityAlertRuleConfig(models.Model):
    OPERATOR_CHOICES = [
        ("gt", ">"),
        ("gte", ">="),
        ("lt", "<"),
        ("lte", "<="),
        ("eq", "="),
        ("neq", "!="),
        ("contains", "Contains"),
        ("regex", "Regex"),
        ("baseline_deviation", "Baseline deviation"),
    ]

    code = models.CharField(max_length=160, unique=True)
    name = models.CharField(max_length=200)
    enabled = models.BooleanField(default=True, db_index=True)
    source_type = models.CharField(max_length=80, blank=True, db_index=True)
    metric_name = models.CharField(max_length=120, blank=True, db_index=True)
    condition_operator = models.CharField(max_length=32, choices=OPERATOR_CHOICES, default="gte")
    threshold_value = models.CharField(max_length=120, blank=True)
    threshold_json = models.JSONField(default=dict, blank=True)
    severity = models.CharField(max_length=24, choices=Severity.choices, default=Severity.WARNING)
    cooldown_minutes = models.PositiveIntegerField(default=60)
    dedup_window_minutes = models.PositiveIntegerField(default=1440)
    auto_create_ticket = models.BooleanField(default=False)
    auto_create_evidence_container = models.BooleanField(default=True)
    description = models.TextField(blank=True)
    last_triggered_at = models.DateTimeField(null=True, blank=True)
    trigger_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    def __str__(self):
        return self.name


class SecurityMailboxMessage(models.Model):
    source = models.ForeignKey(SecuritySource, on_delete=models.CASCADE, related_name="mailbox_messages")
    external_id = models.CharField(max_length=255, blank=True, db_index=True)
    sender = models.EmailField(blank=True)
    subject = models.CharField(max_length=255)
    body = models.TextField(blank=True)
    received_at = models.DateTimeField(default=timezone.now, db_index=True)
    parse_status = models.CharField(max_length=24, choices=ParseStatus.choices, default=ParseStatus.PENDING, db_index=True)
    fingerprint = models.CharField(max_length=64, blank=True, db_index=True)
    raw_payload = models.JSONField(default=dict, blank=True)
    pipeline_result = models.JSONField(default=dict, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["source", "received_at"]),
            models.Index(fields=["source", "fingerprint"]),
        ]

    def save(self, *args, **kwargs):
        if not self.fingerprint:
            seed = f"{self.source_id}:{self.external_id}:{self.subject}:{self.received_at.isoformat()}"
            self.fingerprint = hashlib.sha256(seed.encode()).hexdigest()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.subject


class SecuritySourceFile(models.Model):
    source = models.ForeignKey(SecuritySource, on_delete=models.CASCADE, related_name="files")
    original_name = models.CharField(max_length=255)
    file_type = models.CharField(max_length=32, choices=SourceType.choices)
    content = models.TextField(blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True, db_index=True)
    parse_status = models.CharField(max_length=24, choices=ParseStatus.choices, default=ParseStatus.PENDING, db_index=True)
    fingerprint = models.CharField(max_length=64, blank=True, db_index=True)
    raw_payload = models.JSONField(default=dict, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["source", "uploaded_at"]),
            models.Index(fields=["source", "fingerprint"]),
        ]

    def save(self, *args, **kwargs):
        if not self.fingerprint:
            seed = f"{self.source_id}:{self.original_name}:{self.content[:500]}"
            self.fingerprint = hashlib.sha256(seed.encode()).hexdigest()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.original_name


class SecurityReport(models.Model):
    source = models.ForeignKey(SecuritySource, on_delete=models.CASCADE, related_name="reports")
    mailbox_message = models.ForeignKey(SecurityMailboxMessage, on_delete=models.SET_NULL, null=True, blank=True)
    source_file = models.ForeignKey(SecuritySourceFile, on_delete=models.SET_NULL, null=True, blank=True)
    report_type = models.CharField(max_length=100, db_index=True)
    title = models.CharField(max_length=255)
    report_date = models.DateField(default=timezone.localdate, db_index=True)
    parser_name = models.CharField(max_length=160)
    parse_status = models.CharField(max_length=24, choices=ParseStatus.choices, default=ParseStatus.PARSED, db_index=True)
    parsed_payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=["source", "report_date"]),
            models.Index(fields=["report_type", "parse_status"]),
        ]

    def __str__(self):
        return self.title


class SecurityReportMetric(models.Model):
    report = models.ForeignKey(SecurityReport, on_delete=models.CASCADE, related_name="metrics")
    name = models.CharField(max_length=120, db_index=True)
    value = models.FloatField()
    unit = models.CharField(max_length=40, blank=True)
    labels = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["name", "created_at"]),
        ]


class SecurityAsset(models.Model):
    source = models.ForeignKey(SecuritySource, on_delete=models.SET_NULL, null=True, blank=True)
    hostname = models.CharField(max_length=255, db_index=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True, db_index=True)
    asset_type = models.CharField(max_length=80, blank=True)
    owner = models.CharField(max_length=120, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    hub_asset = models.ForeignKey(
        "assets.Asset",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="security_assets",
        help_text="Asset del registro HUB collegato (match ip_address↔endpoint IP / hostname↔nome).",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("source", "hostname")]
        indexes = [
            models.Index(fields=["hostname", "asset_type"]),
        ]

    def __str__(self):
        return self.hostname


class SecurityEventRecord(models.Model):
    source = models.ForeignKey(SecuritySource, on_delete=models.CASCADE, related_name="events")
    report = models.ForeignKey(SecurityReport, on_delete=models.SET_NULL, null=True, blank=True, related_name="events")
    asset = models.ForeignKey(SecurityAsset, on_delete=models.SET_NULL, null=True, blank=True)
    event_type = models.CharField(max_length=120, db_index=True)
    severity = models.CharField(max_length=24, choices=Severity.choices, default=Severity.INFO, db_index=True)
    occurred_at = models.DateTimeField(default=timezone.now, db_index=True)
    fingerprint = models.CharField(max_length=64, db_index=True)
    dedup_hash = models.CharField(max_length=64, db_index=True)
    payload = models.JSONField(default=dict, blank=True)
    # Senza indice singolo: sec_event_supp_quando ha «suppressed» in testa.
    suppressed = models.BooleanField(default=False)
    decision_trace = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=["source", "occurred_at"]),
            models.Index(fields=["severity", "occurred_at"]),
            models.Index(fields=["asset", "occurred_at"]),
            models.Index(fields=["dedup_hash", "event_type"]),
            models.Index(fields=["event_type", "occurred_at"], name="sec_event_tipo_quando_idx"),
            # Eventi non soppressi per giorno (postura): al posto dell'indice singolo su «suppressed».
            # Mai payload o decision_trace negli INCLUDE: le query leggono solo le colonne che servono.
            models.Index(fields=["suppressed", "occurred_at"], name="sec_event_supp_quando"),
        ]

    def __str__(self):
        return f"{self.event_type} {self.severity}"


class SecurityAlert(models.Model):
    source = models.ForeignKey(SecuritySource, on_delete=models.CASCADE, related_name="alerts")
    event = models.ForeignKey(SecurityEventRecord, on_delete=models.SET_NULL, null=True, blank=True, related_name="alerts")
    title = models.CharField(max_length=255)
    severity = models.CharField(max_length=24, choices=Severity.choices, db_index=True)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.NEW, db_index=True)
    dedup_hash = models.CharField(max_length=64, db_index=True)
    decision_trace = models.JSONField(default=dict)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    snoozed_until = models.DateTimeField(null=True, blank=True)
    status_reason = models.TextField(blank=True)
    # Perché è stato chiuso a mano, scelto da un elenco (services.alert_lifecycle.MOTIVI_CHIUSURA): «azione fatta» o
    # «rientrato da solo» non si distinguevano dal testo libero (analisi SOC 14/12/2026, blocco 6). Vuoto = chiusura
    # automatica, riaperto o chiuso prima del 14/12/2026.
    motivo_chiusura = models.CharField(max_length=20, blank=True, default="", db_index=True)
    owner = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["source", "severity", "status"]),
            models.Index(fields=["dedup_hash", "status"]),
        ]
        constraints = [
            # The dedup was check-then-create with nothing underneath it: two workers
            # (Celery, `ingest_security_mailbox --loop`, the Inbox Workbench) evaluating
            # the same finding at the same time both saw "no alert yet" and both created
            # one. Duplicates therefore appeared precisely during a burst - when the same
            # report arrives twice - i.e. exactly when dedup is supposed to earn its keep.
            # A partial unique index makes the database the arbiter: one live alert per
            # (source, dedup_hash). Closed alerts are exempt, so the same finding can
            # legitimately re-open later.
            models.UniqueConstraint(
                fields=["source", "dedup_hash"],
                condition=models.Q(status__in=["new", "open", "acknowledged", "in_progress", "snoozed", "muted"]),
                name="uniq_active_alert_per_source_dedup",
            ),
        ]

    def __str__(self):
        return self.title


class SecurityEvidenceContainer(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source = models.ForeignKey(SecuritySource, on_delete=models.CASCADE)
    alert = models.ForeignKey(SecurityAlert, on_delete=models.SET_NULL, null=True, blank=True, related_name="evidence_containers")
    title = models.CharField(max_length=255)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.OPEN, db_index=True)
    decision_trace = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    # Integrità delle prove (ISO 27001 5.28): impronta SHA-256 del contenuto al momento del sigillo,
    # esito dell'ultima verifica («verified» = coincide, «altered» = il contenuto è cambiato).
    sha256 = models.CharField(max_length=64, blank=True, default="", db_index=True)
    sigillata_il = models.DateTimeField(null=True, blank=True)
    integrita = models.CharField(max_length=12, blank=True, default="")
    integrita_verificata_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["source", "status", "created_at"]),
        ]

    def __str__(self):
        return self.title


class SecurityEvidenceCustody(models.Model):
    """Catena di custodia di un contenitore di prove: chi l'ha creato, guardato, esportato, verificato."""

    container = models.ForeignKey(SecurityEvidenceContainer, on_delete=models.CASCADE, related_name="custodia")
    azione = models.CharField(max_length=24, db_index=True)  # created | sealed | viewed | exported | verified
    actor = models.CharField(max_length=150, default="system")
    esito = models.CharField(max_length=12, blank=True, default="")
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "Custodia evidenza"
        verbose_name_plural = "Custodia evidenze"

    def __str__(self):
        return f"{self.azione} {self.actor} {self.container_id}"


class SecurityEvidenceItem(models.Model):
    container = models.ForeignKey(SecurityEvidenceContainer, on_delete=models.CASCADE, related_name="items")
    event = models.ForeignKey(SecurityEventRecord, on_delete=models.SET_NULL, null=True, blank=True)
    report = models.ForeignKey(SecurityReport, on_delete=models.SET_NULL, null=True, blank=True)
    item_type = models.CharField(max_length=80)
    content = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)


class SecurityVulnerabilityFinding(models.Model):
    source = models.ForeignKey(SecuritySource, on_delete=models.CASCADE)
    report = models.ForeignKey(SecurityReport, on_delete=models.SET_NULL, null=True, blank=True)
    asset = models.ForeignKey(SecurityAsset, on_delete=models.SET_NULL, null=True, blank=True)
    cve = models.CharField(max_length=32, db_index=True)
    affected_product = models.CharField(max_length=255, db_index=True)
    cvss = models.FloatField(db_index=True)
    exposed_devices = models.PositiveIntegerField(default=0)
    severity = models.CharField(max_length=24, choices=Severity.choices, db_index=True)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.OPEN, db_index=True)
    dedup_hash = models.CharField(max_length=64, db_index=True)
    payload = models.JSONField(default=dict, blank=True)
    first_seen_at = models.DateTimeField(default=timezone.now, db_index=True)
    last_seen_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=["source", "cve", "affected_product"]),
            models.Index(fields=["severity", "status"]),
        ]

    def __str__(self):
        return f"{self.cve} {self.affected_product}"


class BackupJobRecord(models.Model):
    source = models.ForeignKey(SecuritySource, on_delete=models.CASCADE)
    report = models.ForeignKey(SecurityReport, on_delete=models.SET_NULL, null=True, blank=True)
    job_name = models.CharField(max_length=255, db_index=True)
    status = models.CharField(max_length=40, db_index=True)
    started_at = models.DateTimeField(null=True, blank=True, db_index=True)
    completed_at = models.DateTimeField(null=True, blank=True, db_index=True)
    protected_items = models.PositiveIntegerField(default=0)
    payload = models.JSONField(default=dict, blank=True)
    dedup_hash = models.CharField(max_length=64, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)


class SecurityKpiSnapshot(models.Model):
    source = models.ForeignKey(SecuritySource, on_delete=models.SET_NULL, null=True, blank=True)
    snapshot_date = models.DateField(db_index=True)
    name = models.CharField(max_length=120, db_index=True)
    value = models.FloatField()
    labels = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        unique_together = [("source", "snapshot_date", "name")]
        indexes = [
            models.Index(fields=["snapshot_date", "name"]),
        ]


class SecurityAlertSuppressionRule(models.Model):
    name = models.CharField(max_length=160)
    source = models.ForeignKey(SecuritySource, on_delete=models.SET_NULL, null=True, blank=True)
    event_type = models.CharField(max_length=120, blank=True, db_index=True)
    severity = models.CharField(max_length=24, choices=Severity.choices, blank=True, db_index=True)
    match_payload = models.JSONField(default=dict, blank=True)
    scope_type = models.CharField(max_length=32, default="alert_type", db_index=True)
    conditions_json = models.JSONField(default=dict, blank=True)
    reason = models.TextField()
    owner = models.CharField(max_length=120, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    starts_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="created_suppression_rules")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    hit_count = models.PositiveIntegerField(default=0)
    last_hit_at = models.DateTimeField(null=True, blank=True)
    # Soppressione appresa (owner «system:learned»): ambito = impronta esatta dell'alert,
    # mai più largo; non scatta se l'evento è più grave delle disattivazioni che l'hanno creata.
    fingerprint = models.CharField(max_length=64, blank=True, db_index=True)
    max_severity = models.CharField(max_length=24, choices=Severity.choices, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_reason = models.TextField(blank=True)
    # Scritto dal ciclo del SOC quando manda il promemoria «in scadenza» (services/soppressioni_scadenza.py).
    promemoria_il = models.DateTimeField(null=True, blank=True)

    LEARNED_OWNER = "system:learned"
    LEARNED_SCOPE = "learned_fingerprint"
    CLOSING_SCOPE = "alla_chiusura"  # «non avvisarmi più per questi» (services/silenzia.py)

    @property
    def is_learned(self):
        return self.owner == self.LEARNED_OWNER

    def matches(self, event):
        now = timezone.now()
        if self.starts_at and self.starts_at > now:
            return False
        if self.expires_at and self.expires_at <= now:
            return False
        if self.fingerprint:
            from security.services.learned_suppression import learned_rule_matches

            return learned_rule_matches(self, event)
        if self.source_id and self.source_id != event.source_id:
            return False
        if self.event_type and self.event_type != event.event_type:
            return False
        if self.severity and self.severity != event.severity:
            return False
        if self.scope_type == self.CLOSING_SCOPE:
            from security.services.silenzia import vale_ancora

            return vale_ancora(self, event)
        conditions = self.conditions_json or self.match_payload or {}
        return all(event.payload.get(key) == value for key, value in conditions.items())

    @property
    def enabled(self):
        return self.is_active

    @property
    def is_expired(self):
        return bool(self.expires_at and self.expires_at <= timezone.now())

    def __str__(self):
        return self.name


SEVERITY_RANK = {Severity.INFO: 0, Severity.LOW: 1, Severity.MEDIUM: 2, Severity.WARNING: 3, Severity.HIGH: 4, Severity.CRITICAL: 5}


class SecurityAlertDismissal(models.Model):
    """Una disattivazione manuale di un alert (falso positivo, non rilevante, rischio accettato, silenzia).

    È la materia prima della soppressione appresa: N disattivazioni della stessa impronta
    nella finestra configurata creano una regola. Chiusure automatiche e «risolto» non
    finiscono qui. ``counted=False`` = azzerata da una riapertura manuale.
    """

    KIND_FALSE_POSITIVE = "false_positive"
    KIND_NOT_RELEVANT = "not_relevant"
    KIND_ACCEPTED_RISK = "accepted_risk"
    KIND_MUTE = "mute"
    KIND_CHOICES = [
        (KIND_FALSE_POSITIVE, "Falso positivo"),
        (KIND_NOT_RELEVANT, "Non rilevante"),
        (KIND_ACCEPTED_RISK, "Rischio accettato"),
        (KIND_MUTE, "Silenziato"),
    ]

    alert = models.ForeignKey(SecurityAlert, on_delete=models.CASCADE, related_name="dismissals")
    source = models.ForeignKey(SecuritySource, on_delete=models.SET_NULL, null=True, blank=True)
    event_type = models.CharField(max_length=120, blank=True)
    fingerprint = models.CharField(max_length=64, blank=True, db_index=True)
    fingerprint_fields = models.JSONField(default=dict, blank=True)
    kind = models.CharField(max_length=24, choices=KIND_CHOICES)
    severity = models.CharField(max_length=24, choices=Severity.choices, blank=True)
    actor = models.CharField(max_length=120)
    reason = models.TextField()
    batch = models.CharField(max_length=64, blank=True)
    by_config_user = models.BooleanField(default=False)
    counted = models.BooleanField(default=True)
    learned_rule = models.ForeignKey(SecurityAlertSuppressionRule, on_delete=models.SET_NULL, null=True, blank=True, related_name="dismissals")
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["fingerprint", "counted", "created_at"], name="sec_dismiss_fp_idx")]

    def __str__(self):
        return f"{self.get_kind_display()} alert {self.alert_id}"


class BackupExpectedJobConfig(models.Model):
    job_name = models.CharField(max_length=255, db_index=True)
    device_name = models.CharField(max_length=255, blank=True, db_index=True)
    nas_name = models.CharField(max_length=255, blank=True, db_index=True)
    enabled = models.BooleanField(default=True, db_index=True)
    critical_asset = models.BooleanField(default=False)
    expected_days_of_week = models.JSONField(default=list, blank=True)
    expected_start_time_from = models.TimeField(null=True, blank=True)
    expected_start_time_to = models.TimeField(null=True, blank=True)
    max_duration_minutes = models.PositiveIntegerField(default=0)
    min_transferred_gb = models.FloatField(null=True, blank=True)
    max_transferred_gb = models.FloatField(null=True, blank=True)
    missing_after_hours = models.PositiveIntegerField(default=30)
    alert_on_missing = models.BooleanField(default=True)
    alert_on_failure = models.BooleanField(default=True)
    alert_on_duration_anomaly = models.BooleanField(default=True)
    alert_on_size_anomaly = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        unique_together = [("job_name", "device_name", "nas_name")]
        indexes = [
            models.Index(fields=["enabled", "critical_asset"]),
        ]

    def __str__(self):
        return f"{self.job_name} / {self.device_name or '*'}"


class SecurityNotificationChannel(models.Model):
    CHANNEL_CHOICES = [
        ("email", "Email"),
        ("teams_webhook", "Teams webhook"),
        ("dashboard", "Dashboard"),
    ]

    name = models.CharField(max_length=160, unique=True)
    channel_type = models.CharField(max_length=32, choices=CHANNEL_CHOICES, db_index=True)
    enabled = models.BooleanField(default=True, db_index=True)
    severity_min = models.CharField(max_length=24, choices=Severity.choices, default=Severity.WARNING)
    recipients = models.TextField(blank=True)
    webhook_url_secret_ref = models.CharField(max_length=255, blank=True)
    notify_on_new_alert = models.BooleanField(default=True)
    notify_on_ticket_created = models.BooleanField(default=True)
    notify_on_sla_breach = models.BooleanField(default=True)
    cooldown_minutes = models.PositiveIntegerField(default=60)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    @property
    def masked_secret(self):
        return "********" if self.webhook_url_secret_ref else ""

    def __str__(self):
        return self.name


class SecurityNotificationLog(models.Model):
    """Audit trail of every outbound notification attempt, and the source of truth for
    channel cooldown. A security tool must be able to answer "were we told, and when?"."""

    class Outcome(models.TextChoices):
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        COOLDOWN = "cooldown", "Suppressed by cooldown"

    channel = models.ForeignKey(SecurityNotificationChannel, on_delete=models.CASCADE, related_name="notification_logs")
    alert = models.ForeignKey(SecurityAlert, on_delete=models.SET_NULL, null=True, blank=True, related_name="notification_logs")
    ticket = models.ForeignKey("SecurityRemediationTicket", on_delete=models.SET_NULL, null=True, blank=True, related_name="notification_logs")
    event_kind = models.CharField(max_length=32, db_index=True)
    severity = models.CharField(max_length=24, choices=Severity.choices, blank=True, db_index=True)
    dedup_hash = models.CharField(max_length=64, blank=True, db_index=True)
    outcome = models.CharField(max_length=16, choices=Outcome.choices, db_index=True)
    recipients_count = models.PositiveSmallIntegerField(default=0)
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["channel", "dedup_hash", "event_kind", "created_at"]),
            models.Index(fields=["outcome", "created_at"]),
        ]

    def __str__(self):
        return f"{self.channel_id}:{self.event_kind}:{self.outcome}"


class SecurityTicketConfig(models.Model):
    aggregation_strategy = models.CharField(max_length=32, default="per_product")
    default_assignee = models.CharField(max_length=160, blank=True)
    default_group = models.CharField(max_length=160, blank=True)
    statuses = models.JSONField(default=list, blank=True)
    auto_close_enabled = models.BooleanField(default=False)
    reopen_on_recurrence = models.BooleanField(default=True)
    sla_by_severity = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    def __str__(self):
        return "Ticket configuration"


class SecurityConfigurationAuditLog(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    action = models.CharField(max_length=80, db_index=True)
    model_name = models.CharField(max_length=120, db_index=True)
    object_id = models.CharField(max_length=80, blank=True)
    object_repr = models.CharField(max_length=255, blank=True)
    field_name = models.CharField(max_length=120, blank=True)
    old_value = models.TextField(blank=True)
    new_value = models.TextField(blank=True)
    request_ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=["model_name", "created_at"]),
        ]


class SecurityRemediationTicket(models.Model):
    source = models.ForeignKey(SecuritySource, on_delete=models.CASCADE)
    alert = models.ForeignKey(SecurityAlert, on_delete=models.SET_NULL, null=True, blank=True, related_name="tickets")
    linked_alerts = models.ManyToManyField(SecurityAlert, blank=True, related_name="linked_remediation_tickets")
    cve = models.CharField(max_length=32, blank=True, db_index=True)
    cve_ids = models.JSONField(default=list, blank=True)
    affected_product = models.CharField(max_length=255, blank=True, db_index=True)
    organization = models.CharField(max_length=255, blank=True, db_index=True)
    source_system = models.CharField(max_length=80, blank=True, db_index=True)
    title = models.CharField(max_length=255)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.OPEN, db_index=True)
    severity = models.CharField(max_length=24, choices=Severity.choices, default=Severity.WARNING, db_index=True)
    max_cvss = models.FloatField(default=0)
    max_exposed_devices = models.PositiveIntegerField(default=0)
    first_seen_at = models.DateTimeField(default=timezone.now, db_index=True)
    last_seen_at = models.DateTimeField(default=timezone.now, db_index=True)
    occurrence_count = models.PositiveIntegerField(default=1)
    dedup_hash = models.CharField(max_length=64, db_index=True)
    evidence = models.ManyToManyField(SecurityEvidenceContainer, blank=True, related_name="tickets")
    # Gestione del caso: il ticket è un alert "complesso" su cui si lavora.
    ORIGIN_AUTO = "auto"
    ORIGIN_MANUAL = "manual"
    ORIGIN_CHOICES = [(ORIGIN_AUTO, "Automatico"), (ORIGIN_MANUAL, "Aperto a mano")]
    origin = models.CharField(max_length=16, choices=ORIGIN_CHOICES, default=ORIGIN_AUTO, db_index=True)
    description = models.TextField(blank=True)
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="security_cases_assigned"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="security_cases_created"
    )
    # Lavoro passato a una ditta esterna: il ticket HUB (modulo Ticket) con il fornitore delegato.
    ticket_hub = models.ForeignKey("tickets.Ticket", on_delete=models.SET_NULL, null=True, blank=True, related_name="casi_soc")
    closed_at = models.DateTimeField(null=True, blank=True)
    resolution = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["source", "cve", "affected_product", "status"]),
            models.Index(fields=["dedup_hash", "status"]),
        ]
        constraints = [
            # Same reasoning as SecurityAlert: one live remediation ticket per
            # (source, dedup_hash). A closed ticket does not block a new one when the
            # same vulnerability comes back.
            models.UniqueConstraint(
                fields=["source", "dedup_hash"],
                condition=models.Q(status__in=["new", "open", "in_progress"]),
                name="uniq_active_ticket_per_source_dedup",
            ),
        ]

    def __str__(self):
        return self.title


class SecurityCaseNote(models.Model):
    """Nota di lavoro su un caso (ticket). Solo aggiunta: è parte della traccia."""

    ticket = models.ForeignKey(SecurityRemediationTicket, on_delete=models.CASCADE, related_name="notes")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]


class SecurityCaseTask(models.Model):
    """Attività spuntabile di un caso (es. «aggiornare Chrome sui 12 PC»)."""

    ticket = models.ForeignKey(SecurityRemediationTicket, on_delete=models.CASCADE, related_name="tasks")
    title = models.CharField(max_length=255)
    # PC di una CVE (cve_lavoro): l'attività si spunta da sola quando l'inventario non lo vede più esposto.
    cve_host = models.CharField(max_length=255, blank=True, default="")
    done = models.BooleanField(default=False, db_index=True)
    done_at = models.DateTimeField(null=True, blank=True)
    done_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["done", "created_at", "id"]


class SecurityAlertActionLog(models.Model):
    alert = models.ForeignKey(SecurityAlert, on_delete=models.SET_NULL, null=True, blank=True, related_name="action_logs")
    ticket = models.ForeignKey(SecurityRemediationTicket, on_delete=models.SET_NULL, null=True, blank=True, related_name="action_logs")
    action = models.CharField(max_length=120, db_index=True)
    actor = models.CharField(max_length=120, default="system")
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=["action", "created_at"]),
        ]


class SecurityMailboxSource(models.Model):
    SOURCE_TYPE_CHOICES = [
        ("manual", "Manual"),
        ("mock", "Mock"),
        ("graph", "Microsoft Graph"),
        ("imap", "IMAP"),
    ]

    name = models.CharField(max_length=160, unique=True)
    code = models.CharField(max_length=80, unique=True, db_index=True)
    enabled = models.BooleanField(default=True, db_index=True)
    source_type = models.CharField(max_length=32, choices=SOURCE_TYPE_CHOICES, default="manual")
    mailbox_address = models.EmailField(blank=True)
    description = models.TextField(blank=True)
    sender_allowlist_text = models.TextField(blank=True)
    require_verified_sender = models.BooleanField(
        default=False,
        help_text=(
            "Accept a message only if the receiving mail system authenticated the sender "
            "(DKIM or SPF pass, no DMARC failure). Requires a provider that exposes the "
            "Authentication-Results header, e.g. Microsoft Graph. Fail-closed: messages "
            "without the header are rejected."
        ),
    )
    subject_include_text = models.TextField(blank=True)
    subject_exclude_text = models.TextField(blank=True)
    body_include_text = models.TextField(blank=True)
    attachment_extensions = models.CharField(max_length=255, blank=True)
    max_messages_per_run = models.PositiveIntegerField(default=50)
    expected_every_hours = models.PositiveSmallIntegerField(
        default=0,
        help_text=(
            "How often a report is expected from this source, in hours (0 = no expectation). "
            "A source that goes quiet raises an alert: the absence of a report is itself a "
            "signal, and it is the one failure the system cannot see by looking at what arrives."
        ),
    )
    mark_as_read_after_import = models.BooleanField(default=False)
    # Cartelle da leggere, scelte dalla pagina della casella: [{"id": <id Graph>, "path": "Posta in arrivo/Report"}].
    # Vuoto = tutta la casella tranne Posta inviata, Bozze, In uscita. Ogni cartella include le sue sottocartelle.
    folders = models.JSONField(default=list, blank=True)
    process_attachments = models.BooleanField(default=True)
    process_email_body = models.BooleanField(default=True)
    last_run_at = models.DateTimeField(null=True, blank=True)
    last_success_at = models.DateTimeField(null=True, blank=True)
    last_error_at = models.DateTimeField(null=True, blank=True)
    last_error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["enabled", "source_type"]),
        ]

    def __str__(self):
        return self.name


class SecurityMailboxIngestionRun(models.Model):
    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("running", "Running"),
        ("success", "Success"),
        ("partial", "Partial"),
        ("failed", "Failed"),
    ]

    source = models.ForeignKey(SecurityMailboxSource, on_delete=models.CASCADE, related_name="ingestion_runs")
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default="pending", db_index=True)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    imported_messages_count = models.PositiveIntegerField(default=0)
    skipped_messages_count = models.PositiveIntegerField(default=0)
    duplicate_messages_count = models.PositiveIntegerField(default=0)
    imported_files_count = models.PositiveIntegerField(default=0)
    processed_items_count = models.PositiveIntegerField(default=0)
    generated_alerts_count = models.PositiveIntegerField(default=0)
    error_message = models.TextField(blank=True)
    details = models.JSONField(default=dict, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["source", "started_at"]),
            models.Index(fields=["status", "started_at"]),
        ]

    def __str__(self):
        return f"{self.source.name} - {self.started_at.strftime('%Y-%m-%d %H:%M')}"


class SecurityAiInteractionLog(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    action = models.CharField(max_length=80, db_index=True)
    provider = models.CharField(max_length=80, blank=True)
    model = models.CharField(max_length=160, blank=True)
    status = models.CharField(max_length=32, db_index=True)
    page = models.CharField(max_length=80, blank=True)
    object_type = models.CharField(max_length=80, blank=True)
    object_id = models.CharField(max_length=80, blank=True)
    request_chars = models.PositiveIntegerField(default=0)
    response_chars = models.PositiveIntegerField(default=0)
    latency_ms = models.PositiveIntegerField(default=0)
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "created_at"]),
            models.Index(fields=["action", "created_at"]),
            models.Index(fields=["status", "created_at"]),
        ]

    def __str__(self):
        return f"{self.action} - {self.status}"


class AIKnowledgeDocument(models.Model):
    title = models.CharField(max_length=255)
    source_type = models.CharField(max_length=80, db_index=True)
    source_object_type = models.CharField(max_length=80, blank=True, db_index=True)
    source_object_id = models.CharField(max_length=80, blank=True, db_index=True)
    content_hash = models.CharField(max_length=64, db_index=True)
    raw_text = models.TextField()
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-created_at"]
        indexes = [
            models.Index(fields=["source_type", "source_object_type"]),
            models.Index(fields=["source_object_type", "source_object_id"]),
            models.Index(fields=["content_hash"]),
        ]

    def __str__(self):
        return self.title


class AIKnowledgeChunk(models.Model):
    document = models.ForeignKey(AIKnowledgeDocument, on_delete=models.CASCADE, related_name="chunks")
    chunk_index = models.PositiveIntegerField()
    text = models.TextField()
    text_hash = models.CharField(max_length=64, db_index=True)
    embedding = models.JSONField(default=list, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["document", "chunk_index"]
        unique_together = [("document", "chunk_index")]
        indexes = [
            models.Index(fields=["document", "chunk_index"]),
            models.Index(fields=["text_hash"]),
        ]

    def __str__(self):
        return f"{self.document_id} chunk {self.chunk_index}"


class AIKnowledgeEmbedding(models.Model):
    chunk = models.OneToOneField(AIKnowledgeChunk, on_delete=models.CASCADE, related_name="knowledge_embedding")
    provider = models.CharField(max_length=80, db_index=True)
    model_name = models.CharField(max_length=160, blank=True)
    dimensions = models.PositiveIntegerField(default=384, db_index=True)
    embedding_hash = models.CharField(max_length=64, db_index=True)
    embedding = models.JSONField(default=list, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["chunk__document", "chunk__chunk_index"]
        indexes = [
            models.Index(fields=["provider", "model_name", "dimensions"], name="security_ai_provide_2705a6_idx"),
            models.Index(fields=["embedding_hash"], name="security_ai_embeddi_cb8f77_idx"),
        ]

    def __str__(self):
        return f"{self.provider}:{self.model_name or 'default'} chunk {self.chunk_id}"


class AIMemoryFact(models.Model):
    scope = models.CharField(max_length=80, default="global", db_index=True)
    key = models.CharField(max_length=160, db_index=True)
    value = models.TextField()
    category = models.CharField(max_length=80, blank=True, db_index=True)
    confidence = models.FloatField(default=1.0)
    is_approved = models.BooleanField(default=False, db_index=True)
    source = models.CharField(max_length=160, blank=True)
    source_object_type = models.CharField(max_length=80, blank=True, db_index=True)
    source_object_id = models.CharField(max_length=80, blank=True, db_index=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["scope", "category", "key"]
        unique_together = [("scope", "key", "category")]
        indexes = [
            models.Index(fields=["scope", "category", "is_approved"]),
            models.Index(fields=["source_object_type", "source_object_id"]),
        ]

    def __str__(self):
        return f"{self.scope}:{self.key}"


class AIConversation(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    title = models.CharField(max_length=255, blank=True)
    context_type = models.CharField(max_length=80, blank=True, db_index=True)
    context_object_id = models.CharField(max_length=80, blank=True, db_index=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-created_at"]
        indexes = [
            models.Index(fields=["user", "updated_at"]),
            models.Index(fields=["context_type", "context_object_id"]),
        ]

    def __str__(self):
        return self.title or f"Conversation #{self.pk}"


class AIConversationMessage(models.Model):
    class Role(models.TextChoices):
        USER = "user", "User"
        ASSISTANT = "assistant", "Assistant"
        SYSTEM = "system", "System"
        TOOL = "tool", "Tool"

    conversation = models.ForeignKey(AIConversation, on_delete=models.CASCADE, related_name="messages")
    role = models.CharField(max_length=16, choices=Role.choices)
    content = models.TextField()
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [
            models.Index(fields=["conversation", "created_at"]),
            models.Index(fields=["role", "created_at"]),
        ]

    def __str__(self):
        return f"{self.conversation_id}:{self.role}"


class SecurityVpnAccess(models.Model):
    """Storico degli accessi VPN letti dai report (consentiti e negati).

    Una riga per accesso. Prima il parser calcolava le righe ma nessuno le salvava:
    restavano solo i contatori. Il dedup e' per sorgente: rileggere lo stesso report o
    un report che ne ricopre il periodo non duplica gli accessi.
    """

    ACTION_ALLOWED = "allowed"
    ACTION_DENIED = "denied"
    ACTION_CHOICES = [(ACTION_ALLOWED, "Consentito"), (ACTION_DENIED, "Negato")]

    source = models.ForeignKey(SecuritySource, on_delete=models.CASCADE, related_name="vpn_accesses")
    report = models.ForeignKey(SecurityReport, on_delete=models.SET_NULL, null=True, blank=True, related_name="vpn_accesses")
    action = models.CharField(max_length=16, choices=ACTION_CHOICES, db_index=True)
    username = models.CharField(max_length=255, blank=True, db_index=True)
    source_ip = models.CharField(max_length=64, blank=True, db_index=True)
    login_at = models.DateTimeField(null=True, blank=True, db_index=True)
    logout_at = models.DateTimeField(null=True, blank=True)
    duration_seconds = models.PositiveIntegerField(default=0)
    method = models.CharField(max_length=64, blank=True)
    # vpn / firewall / guest / other: il report Authentication del Firebox elenca anche i login
    # «Firewall» (centinaia al giorno di un servizio): non sono accessi VPN.
    kind = models.CharField(max_length=16, blank=True, default="", db_index=True)
    reason = models.CharField(max_length=300, blank=True)
    firebox_name = models.CharField(max_length=120, blank=True)
    dedup_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-login_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["source", "dedup_hash"], name="uniq_vpn_access_source_hash"),
        ]
        indexes = [
            models.Index(fields=["source", "login_at"]),
            models.Index(fields=["username", "login_at"]),
            models.Index(fields=["action", "login_at"], name="sec_vpn_azione_quando_idx"),
        ]

    def __str__(self):
        return f"{self.action} {self.username} {self.source_ip}"


class SecurityAssetSignal(models.Model):
    """Un fatto di sicurezza/backup riferito a un dispositivo (un backup, un rilevamento, una minaccia).

    Serve a mostrare sull'asset HUB collegato cosa dicono i report su di lui. Il dispositivo e'
    il `SecurityAsset`, che a sua volta si collega (con conferma manuale) all'asset del registro.
    """

    KIND_BACKUP = "backup"
    KIND_DETECTIONS = "endpoint_detections"
    KIND_THREAT = "endpoint_threat"

    asset = models.ForeignKey(SecurityAsset, on_delete=models.CASCADE, related_name="signals")
    source = models.ForeignKey(SecuritySource, on_delete=models.SET_NULL, null=True, blank=True)
    report = models.ForeignKey(SecurityReport, on_delete=models.SET_NULL, null=True, blank=True, related_name="asset_signals")
    kind = models.CharField(max_length=32, db_index=True)
    status = models.CharField(max_length=24, blank=True)
    title = models.CharField(max_length=255)
    detail = models.JSONField(default=dict, blank=True)
    occurred_at = models.DateTimeField(db_index=True)
    dedup_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-occurred_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["asset", "dedup_hash"], name="uniq_asset_signal_hash"),
        ]
        indexes = [models.Index(fields=["asset", "kind", "occurred_at"])]

    def __str__(self):
        return f"{self.kind} {self.asset_id} {self.status}"


class SecurityEscalationRule(models.Model):
    """Regola appresa: «questo tipo di evento e' un allarme», insegnata da chi gestisce il SOC.

    Nasce quando una persona promuove ad alert un evento che il motore aveva giudicato a posto
    (solo statistica, sotto soglia). Da li' in poi il motore crea l'alert da solo per gli eventi
    con lo stesso tipo e gli stessi valori scelti (es. stesso computer, stesso job di backup).
    Le regole di soppressione restano piu' forti: chi silenzia esplicitamente vince.
    """

    name = models.CharField(max_length=200)
    source = models.ForeignKey(SecuritySource, on_delete=models.SET_NULL, null=True, blank=True)
    event_type = models.CharField(max_length=120, db_index=True)
    match_payload = models.JSONField(default=dict, blank=True)
    severity = models.CharField(max_length=24, choices=Severity.choices, default=Severity.WARNING)
    reason = models.TextField(blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    origin_event = models.ForeignKey(SecurityEventRecord, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    origin_alert = models.ForeignKey(SecurityAlert, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    hit_count = models.PositiveIntegerField(default=0)
    last_hit_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["event_type", "is_active"], name="sec_escal_type_active_idx")]

    def matches(self, event):
        if not self.is_active or self.event_type != event.event_type:
            return False
        if self.source_id and self.source_id != event.source_id:
            return False
        payload = event.payload or {}
        return all(str(payload.get(key, "")).strip().casefold() == str(value).strip().casefold()
                   for key, value in (self.match_payload or {}).items())

    def __str__(self):
        return self.name


class SecurityIncident(models.Model):
    """Registro degli incidenti di sicurezza (NIS2, D.Lgs. 138/2024 art. 25; GDPR art. 33).

    Un alert è un segnale, un ticket è il lavoro tecnico: l'incidente è il fatto che
    l'organizzazione deve poter ricostruire e, se significativo, notificare al CSIRT Italia
    entro scadenze che partono dal momento in cui se ne è venuti a conoscenza
    (``detected_at``): pre-notifica 24 h, notifica 72 h, relazione finale entro un mese
    dalla notifica. Se coinvolge dati personali, notifica al Garante entro 72 h.
    Le scadenze sono calcolate, non salvate: cambiano se si corregge ``detected_at``.
    """

    STATUS_OPEN = "open"
    STATUS_CONTAINED = "contained"
    STATUS_RESOLVED = "resolved"
    STATUS_CLOSED = "closed"
    STATUS_CHOICES = [
        (STATUS_OPEN, "Aperto"),
        (STATUS_CONTAINED, "Contenuto"),
        (STATUS_RESOLVED, "Risolto"),
        (STATUS_CLOSED, "Chiuso"),
    ]

    CATEGORY_CHOICES = [
        ("malware", "Malware / ransomware"),
        ("phishing", "Phishing / ingegneria sociale"),
        ("unauthorized_access", "Accesso non autorizzato"),
        ("account_compromise", "Account compromesso"),
        ("data_leak", "Fuga o perdita di dati"),
        ("denial_of_service", "Indisponibilità / DoS"),
        ("vulnerability_exploit", "Sfruttamento di vulnerabilità"),
        ("misconfiguration", "Errore di configurazione"),
        ("hardware_failure", "Guasto hardware / infrastruttura"),
        ("physical", "Evento fisico (furto, incendio, allagamento)"),
        ("other", "Altro"),
    ]

    code = models.CharField(max_length=32, blank=True, db_index=True)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=40, choices=CATEGORY_CHOICES, default="other", db_index=True)
    severity = models.CharField(max_length=24, choices=Severity.choices, default=Severity.WARNING, db_index=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_OPEN, db_index=True)
    detected_at = models.DateTimeField(default=timezone.now, db_index=True, help_text="Momento in cui se ne è venuti a conoscenza: da qui partono le scadenze.")
    occurred_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    is_significant = models.BooleanField(default=False, db_index=True)
    significance_criteria = models.JSONField(default=list, blank=True)
    significance_assessed_at = models.DateTimeField(null=True, blank=True)
    significance_assessed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    suspected_malicious = models.BooleanField(default=False)
    cross_border = models.BooleanField(default=False)
    personal_data_breach = models.BooleanField(default=False, db_index=True)

    affected_services = models.TextField(blank=True)
    affected_users_count = models.PositiveIntegerField(null=True, blank=True)
    impact_description = models.TextField(blank=True)
    root_cause = models.TextField(blank=True)
    actions_taken = models.TextField(blank=True)
    lessons_learned = models.TextField(blank=True)

    early_warning_at = models.DateTimeField(null=True, blank=True)
    notification_at = models.DateTimeField(null=True, blank=True)
    final_report_at = models.DateTimeField(null=True, blank=True)
    gdpr_notified_at = models.DateTimeField(null=True, blank=True)
    csirt_reference = models.CharField(max_length=120, blank=True)

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="security_incidents_owned")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    tickets = models.ManyToManyField(SecurityRemediationTicket, blank=True, related_name="incidents")
    alerts = models.ManyToManyField(SecurityAlert, blank=True, related_name="incidents")
    # PC e macchine coinvolti (asset del registro HUB): dagli alert collegati o scelti a mano.
    assets = models.ManyToManyField("assets.Asset", blank=True, related_name="incidenti_soc")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-detected_at", "-id"]
        indexes = [models.Index(fields=["status", "is_significant"], name="sec_incident_status_sig_idx")]

    def __str__(self):
        return f"{self.code or self.pk} {self.title}"


class SecurityIncidentLog(models.Model):
    """Traccia dell'incidente: ogni modifica, notifica e nota. Solo aggiunta."""

    incident = models.ForeignKey(SecurityIncident, on_delete=models.CASCADE, related_name="logs")
    action = models.CharField(max_length=60, db_index=True)
    actor = models.CharField(max_length=150, default="system")
    body = models.TextField(blank=True)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]


# --- Inventario software e impatto CVE sugli asset ------------------------------------------

class SoftwareSourceKind(models.TextChoices):
    WATCHGUARD = "watchguard", "WatchGuard EPDR / Panda"
    BUSINESSLOG = "businesslog", "BusinessLog"
    OTHER = "other", "Altro export"
    SNMP_FIRMWARE = "snmp_firmware", "Firmware da monitoraggio SNMP"
    DEFENDER = "defender", "Microsoft Defender for Endpoint"
    REGISTRO_INFRA = "registro_infra", "Server e virtualizzazione (ESXi, vCenter, iLO, iDRAC)"


class SoftwareImportPreset(models.Model):
    """Mappatura colonne salvata per una fonte (quale colonna è hostname, vendor, prodotto...)."""

    FIELDS = ("hostname", "vendor", "product", "version", "detected_at")
    REQUIRED_FIELDS = ("hostname", "product", "version")

    name = models.CharField(max_length=120, unique=True)
    source_kind = models.CharField(max_length=24, choices=SoftwareSourceKind.choices, default=SoftwareSourceKind.OTHER)
    column_map = models.JSONField(default=dict, blank=True)
    date_format = models.CharField(max_length=40, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class SoftwareInventoryImport(models.Model):
    STATUS_PREVIEW = "preview"
    STATUS_IMPORTED = "imported"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = [(STATUS_PREVIEW, "Anteprima"), (STATUS_IMPORTED, "Importato"), (STATUS_FAILED, "Fallito")]

    source_kind = models.CharField(max_length=24, choices=SoftwareSourceKind.choices, default=SoftwareSourceKind.OTHER)
    preset = models.ForeignKey(SoftwareImportPreset, on_delete=models.SET_NULL, null=True, blank=True, related_name="imports")
    original_name = models.CharField(max_length=255)
    file_sha256 = models.CharField(max_length=64, db_index=True)
    # File in attesa di mappatura: storage privato cifrato, cancellato dopo l'import.
    stored_name = models.CharField(max_length=255, blank=True)
    headers = models.JSONField(default=list, blank=True)
    column_map = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PREVIEW, db_index=True)
    inventory_date = models.DateField(default=timezone.localdate)
    rows_total = models.PositiveIntegerField(default=0)
    rows_imported = models.PositiveIntegerField(default=0)
    rows_skipped = models.PositiveIntegerField(default=0)
    rows_new = models.PositiveIntegerField(default=0)
    rows_marked_missing = models.PositiveIntegerField(default=0)
    skipped_details = models.JSONField(default=list, blank=True)
    hosts_count = models.PositiveIntegerField(default=0)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    imported_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.original_name} ({self.get_source_kind_display()})"


class SoftwareInstallation(models.Model):
    """Un software rilevato su un host da una fonte. Mai cancellato: «non più rilevato» se sparisce."""

    dedup_key = models.CharField(max_length=64, unique=True)
    source_kind = models.CharField(max_length=24, choices=SoftwareSourceKind.choices, db_index=True)
    host = models.CharField(max_length=255, db_index=True)
    host_display = models.CharField(max_length=255, blank=True)
    security_asset = models.ForeignKey(SecurityAsset, on_delete=models.SET_NULL, null=True, blank=True, related_name="software")
    # Senza indice automatico: sec_sw_asset_det_cop ha «hub_asset» in testa.
    hub_asset = models.ForeignKey("assets.Asset", on_delete=models.SET_NULL, null=True, blank=True, related_name="security_software", db_index=False)
    vendor_raw = models.CharField(max_length=255, blank=True)
    product_raw = models.CharField(max_length=255)
    vendor = models.CharField(max_length=120, blank=True, db_index=True)
    product = models.CharField(max_length=160, db_index=True)
    version_raw = models.CharField(max_length=120, blank=True)
    version_norm = models.CharField(max_length=120, blank=True)
    still_detected = models.BooleanField(default=True, db_index=True)
    # Fonti che vedono OGGI questa installazione (es. ["watchguard", "defender"]): lo stesso software
    # sullo stesso PC arrivato da due fonti è UNA riga, non due. ``source_kind`` resta la prima fonte.
    fonti = models.JSONField(default=list, blank=True)
    first_import = models.ForeignKey(SoftwareInventoryImport, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    last_import = models.ForeignKey(SoftwareInventoryImport, on_delete=models.SET_NULL, null=True, blank=True, related_name="installations")
    detected_at = models.DateTimeField(null=True, blank=True)
    seen_at = models.DateTimeField(default=timezone.now)
    last_seen_at = models.DateTimeField(default=timezone.now, db_index=True)
    last_inventory_date = models.DateField(default=timezone.localdate)

    class Meta:
        indexes = [
            # Indici di copertura (SQL Server; altrove «include» è ignorato): le letture per prodotto e per asset
            # prendono host e versione dall'indice. Mai «fonti» (JSON) negli INCLUDE.
            models.Index(fields=["vendor", "product", "still_detected"], include=["host", "version_raw"], name="sec_sw_prod_ver_cop"),
            models.Index(fields=["hub_asset", "still_detected"], include=["host", "vendor", "product", "version_raw"], name="sec_sw_asset_det_cop"),
            models.Index(fields=["source_kind", "host"], name="sec_sw_source_host_idx"),
            # Ultimo inventario dei PC rilevati (cve_chiusura.analisi, migliaia di volte al giorno):
            # indice chiesto da SQL Server in produzione (sys.dm_db_missing_index_*, 13.930 usi).
            models.Index(fields=["still_detected", "host", "last_inventory_date"], name="sec_sw_rilevato_host_idx"),
        ]

    def __str__(self):
        return f"{self.product_raw} {self.version_raw} @ {self.host}"

    @property
    def fonti_etichette(self) -> list[str]:
        nomi = dict(SoftwareSourceKind.choices)
        return [nomi.get(f, f) for f in (self.fonti or [self.source_kind])]


class SoftwareAlias(models.Model):
    """Normalizzazione modificabile da UI: «Microsoft Corporation» → ``microsoft``."""

    KIND_VENDOR = "vendor"
    KIND_PRODUCT = "product"
    KIND_CHOICES = [(KIND_VENDOR, "Vendor"), (KIND_PRODUCT, "Prodotto")]

    kind = models.CharField(max_length=16, choices=KIND_CHOICES)
    raw = models.CharField(max_length=160)
    canonical = models.CharField(max_length=160)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["kind", "raw"]
        constraints = [models.UniqueConstraint(fields=["kind", "raw"], name="uniq_software_alias_kind_raw")]

    def __str__(self):
        return f"{self.raw} → {self.canonical}"


class SoftwareProgrammaRegola(models.Model):
    """Correzione a mano del raggruppamento del Catalogo software, sopra la regola automatica.

    «separa»: ``chiave`` (vendor|product) è un programma a sé. «unisci»: il programma di ``chiave``
    e quello di ``chiave_altra`` sono uno solo; vale anche per le release future di entrambi.
    """

    TIPO_SEPARA = "separa"
    TIPO_UNISCI = "unisci"
    TIPO_CHOICES = [(TIPO_SEPARA, "Separa"), (TIPO_UNISCI, "Unisci")]

    tipo = models.CharField(max_length=16, choices=TIPO_CHOICES)
    chiave = models.CharField(max_length=300)
    chiave_altra = models.CharField(max_length=300, blank=True)
    creato_da = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    creato_il = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]

    def __str__(self):
        return f"{self.tipo}: {self.chiave}" + (f" + {self.chiave_altra}" if self.chiave_altra else "")


class SoftwareNaRule(models.Model):
    """Regola «non applicabile»: i software il cui nome contiene ``pattern`` non hanno CVE da seguire.

    Vale anche per gli import futuri. Non tocca le decisioni delle persone né i software per cui
    esiste già una CVE dal nome simile (quelli restano da decidere a mano).
    """

    pattern = models.CharField(max_length=160)
    vendor = models.CharField(max_length=120, blank=True)
    note = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pattern", "vendor"]
        constraints = [models.UniqueConstraint(fields=["vendor", "pattern"], name="uniq_software_na_rule")]

    def __str__(self):
        return f"{self.vendor + ' · ' if self.vendor else ''}contiene «{self.pattern}»"


class SoftwareCpeMapping(models.Model):
    """Prodotto normalizzato ↔ CPE (vendor:product). I suggerimenti valgono solo dopo conferma."""

    vendor = models.CharField(max_length=120, blank=True)
    product = models.CharField(max_length=160)
    cpe_vendor = models.CharField(max_length=120, blank=True)
    cpe_product = models.CharField(max_length=160, blank=True)
    confirmed = models.BooleanField(default=False, db_index=True)
    not_applicable = models.BooleanField(default=False)
    suggestions = models.JSONField(default=list, blank=True)
    # "" = decisa da una persona; "auto" = collegata dal sistema (nome identico a quello NVD);
    # "auto_rifiutato" = collegamento automatico annullato da una persona: il sistema non lo rifà.
    ORIGIN_MANUAL = ""
    ORIGIN_AUTO = "auto"
    ORIGIN_AUTO_REJECTED = "auto_rifiutato"
    # "regola" = segnata non applicabile da una SoftwareNaRule (si annulla eliminando la regola).
    ORIGIN_RULE = "regola"
    origin = models.CharField(max_length=16, blank=True, default="", db_index=True)
    na_rule = models.ForeignKey(SoftwareNaRule, on_delete=models.SET_NULL, null=True, blank=True, related_name="mappings")
    confirmed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    confirmed_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["vendor", "product"]
        constraints = [models.UniqueConstraint(fields=["vendor", "product"], name="uniq_software_cpe_vendor_product")]
        indexes = [models.Index(fields=["cpe_vendor", "cpe_product"], name="sec_cpe_pair_idx")]

    def __str__(self):
        return f"{self.vendor}/{self.product} → {self.cpe_vendor}:{self.cpe_product}"


class SecurityExternalFeedCache(models.Model):
    """Cache dedicata per NVD / CISA KEV / EPSS (non la DatabaseCache condivisa)."""

    feed = models.CharField(max_length=24, db_index=True)
    key = models.CharField(max_length=190)
    payload = models.JSONField(default=dict, blank=True)
    status_code = models.PositiveIntegerField(default=0)
    error = models.CharField(max_length=500, blank=True)
    fetched_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(db_index=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["feed", "key"], name="uniq_external_feed_key")]


class SecurityCveRecord(models.Model):
    """CVE arricchita da NVD (range di versione per CPE), CISA KEV ed EPSS."""

    cve_id = models.CharField(max_length=32, unique=True)
    description = models.TextField(blank=True)
    cvss = models.FloatField(null=True, blank=True)
    severity = models.CharField(max_length=24, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    nvd_last_modified = models.DateTimeField(null=True, blank=True)
    configurations = models.JSONField(default=list, blank=True)
    ambiguous_configuration = models.BooleanField(default=False)
    kev = models.BooleanField(default=False, db_index=True)
    kev_added = models.DateField(null=True, blank=True)
    kev_due = models.DateField(null=True, blank=True)
    epss = models.FloatField(null=True, blank=True)
    epss_percentile = models.FloatField(null=True, blank=True)
    nvd_fetched_at = models.DateTimeField(null=True, blank=True)
    nvd_error = models.CharField(max_length=300, blank=True)
    impact_computed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["cve_id"]

    def __str__(self):
        return self.cve_id


class SecurityCveImpact(models.Model):
    """Esito per (CVE, host): IMPATTA / NON IMPATTA / DA VERIFICARE, con la spiegazione."""

    IMPACTS = "impacts"
    NOT_IMPACTED = "not_impacted"
    TO_VERIFY = "to_verify"
    OUTCOME_CHOICES = [(IMPACTS, "Impatta"), (NOT_IMPACTED, "Non impatta"), (TO_VERIFY, "Da verificare")]

    cve = models.ForeignKey(SecurityCveRecord, on_delete=models.CASCADE, related_name="impacts")
    host = models.CharField(max_length=255)
    installation = models.ForeignKey(SoftwareInstallation, on_delete=models.SET_NULL, null=True, blank=True, related_name="cve_impacts")
    hub_asset = models.ForeignKey("assets.Asset", on_delete=models.SET_NULL, null=True, blank=True, related_name="security_cve_impacts")
    outcome = models.CharField(max_length=16, choices=OUTCOME_CHOICES, db_index=True)
    explanation = models.TextField()
    inventory_date = models.DateField(null=True, blank=True)
    computed_at = models.DateTimeField(default=timezone.now)
    # Il ricalcolo ricrea le righe: questa data passa da un giro all'altro e dice da quando il PC è esposto.
    aperta_dal = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["cve", "outcome", "host"]
        constraints = [models.UniqueConstraint(fields=["cve", "host"], name="uniq_cve_impact_host")]

    def __str__(self):
        return f"{self.cve_id} {self.host}: {self.outcome}"


class SecurityCveRisoluzione(models.Model):
    """Un PC che non è più esposto a una CVE, e perché (scritto dal ricalcolo degli impatti).

    Il ricalcolo confronta il giro precedente con quello nuovo: il PC che esce dall'elenco lascia
    qui la traccia con la versione di prima e, se il programma c'è ancora, quella di adesso.
    Solo ``aggiornato`` e ``rimosso`` sono correzioni viste nell'inventario; ``pc_assente`` e
    ``rivalutata`` dicono soltanto che il PC non risulta più esposto.
    """

    AGGIORNATO = "aggiornato"
    RIMOSSO = "rimosso"
    PC_ASSENTE = "pc_assente"
    RIVALUTATA = "rivalutata"
    COME_CHOICES = [
        (AGGIORNATO, "Programma aggiornato"),
        (RIMOSSO, "Programma disinstallato"),
        (PC_ASSENTE, "PC non più nell'inventario"),
        (RIVALUTATA, "Rivalutata (dati NVD o regola)"),
    ]
    CORREZIONI = (AGGIORNATO, RIMOSSO)

    cve = models.ForeignKey(SecurityCveRecord, on_delete=models.CASCADE, related_name="risoluzioni")
    host = models.CharField(max_length=255)
    host_display = models.CharField(max_length=255, blank=True, default="")
    hub_asset = models.ForeignKey("assets.Asset", on_delete=models.SET_NULL, null=True, blank=True, related_name="security_cve_risoluzioni")
    software = models.CharField(max_length=255, blank=True, default="")
    chiave = models.CharField(max_length=300, blank=True, default="", help_text="vendor|product del software di prima.")
    versione_prima = models.CharField(max_length=120, blank=True, default="")
    versione_dopo = models.CharField(max_length=120, blank=True, default="")
    come = models.CharField(max_length=16, choices=COME_CHOICES, db_index=True)
    esito_prima = models.CharField(max_length=16, blank=True, default="")
    aperta_dal = models.DateTimeField(null=True, blank=True)
    risolta_il = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-risolta_il", "cve", "host"]
        indexes = [models.Index(fields=["hub_asset", "risolta_il"], name="sec_cve_ris_asset_idx")]

    def __str__(self):
        return f"{self.cve_id} {self.host}: {self.come}"

    @property
    def correzione(self):
        return self.come in self.CORREZIONI


class SecurityAccettazioneRischio(models.Model):
    """Accettazione formale del rischio di una CVE (eccezione, ISO/IEC 27001:2022 8.8).

    Una persona con il permesso di configurazione del SOC decide che per una CVE (su un PC o su
    tutti) la correzione non si fa entro il termine, scrive il motivo e le misure compensative e
    fissa una scadenza (al massimo 12 mesi). Finché è attiva, l'esposizione non fa scattare
    l'alert «oltre il termine di correzione»; alla scadenza l'esposizione conta di nuovo. Tutto
    (creazione, revoca, scadenza, promemoria) resta nell'audit sigillato del portale.
    """

    MESI_MASSIMI = 12
    MOTIVO_MIN = 20

    cve = models.ForeignKey(SecurityCveRecord, on_delete=models.CASCADE, related_name="accettazioni")
    host = models.CharField(max_length=255, blank=True, default="", help_text="Vuoto = tutti i PC.")
    motivo = models.TextField()
    misure_compensative = models.TextField(blank=True, default="")
    approvata_da = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    approvata_il = models.DateTimeField(default=timezone.now)
    scadenza = models.DateField(db_index=True)
    revocata_il = models.DateTimeField(null=True, blank=True)
    revocata_da = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    revoca_motivo = models.CharField(max_length=500, blank=True, default="")
    # Scritti dagli automatismi, una volta sola: promemoria mandato, scadenza registrata.
    promemoria_il = models.DateTimeField(null=True, blank=True)
    scaduta_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-approvata_il"]
        indexes = [models.Index(fields=["cve", "host"], name="sec_acc_rischio_cve_host_idx")]

    def __str__(self):
        return f"{self.cve_id} {self.host or 'tutti i PC'}: fino al {self.scadenza:%d/%m/%Y}"

    def attiva(self, oggi=None):
        oggi = oggi or timezone.localdate()
        return self.revocata_il is None and self.scadenza >= oggi

    @property
    def stato(self):
        if self.revocata_il is not None:
            return "revocata"
        return "attiva" if self.attiva() else "scaduta"

    @property
    def stato_label(self):
        return {"attiva": "Attiva", "scaduta": "Scaduta", "revocata": "Revocata"}[self.stato]


class WatchGuardDispositivo(models.Model):
    """Un PC visto da WatchGuard Endpoint Security (API): gestito (con agente) o trovato in rete senza agente.

    Scritto da ``services.watchguard_api``: ``devices`` + ``devicesprotectionstatus`` per i gestiti,
    ``unmanageddevices`` per quelli senza agente (``gestito=False``). ``presente`` diventa False quando
    il PC non compare più nell'ultima lettura.
    """

    # Stati di protezione dell'API (accumulated_protection_status).
    PROTEZIONE = {0: "Senza protezione", 1: "Attiva", 2: "Disattivata", 3: "In errore", 4: "Errore di installazione",
                  5: "Senza licenza", 6: "Non disponibile"}

    device_id = models.CharField(max_length=120, unique=True)
    gestito = models.BooleanField(default=True, db_index=True)
    host = models.CharField(max_length=255, db_index=True, help_text="Nome normalizzato (minuscolo, senza dominio).")
    host_display = models.CharField(max_length=255, blank=True, default="")
    hub_asset = models.ForeignKey("assets.Asset", on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="watchguard_dispositivi")
    ip = models.CharField(max_length=64, blank=True, default="")
    mac = models.CharField(max_length=400, blank=True, default="", help_text="MAC normalizzati separati da spazio.")
    sistema = models.CharField(max_length=200, blank=True, default="")
    agente = models.CharField(max_length=60, blank=True, default="")
    protezione = models.PositiveSmallIntegerField(null=True, blank=True)
    motore_aggiornato = models.BooleanField(null=True, blank=True)
    riavvio_richiesto = models.BooleanField(default=False)
    isolato = models.BooleanField(default=False)
    ultima_connessione = models.DateTimeField(null=True, blank=True)
    # Solo per i non gestiti: chi l'ha visto in rete e la scheda di rete.
    sonda = models.CharField(max_length=255, blank=True, default="")
    produttore_scheda = models.CharField(max_length=255, blank=True, default="")
    presente = models.BooleanField(default=True, db_index=True)
    letto_il = models.DateTimeField(default=timezone.now)
    primo_visto = models.DateTimeField(null=True, blank=True, help_text="Prima lettura in cui WatchGuard l'ha visto.")
    nome_precedente = models.CharField(max_length=255, blank=True, default="",
                                       help_text="Nome che lo stesso dispositivo aveva prima (stesso device_id): rinominato.")
    rinominato_il = models.DateTimeField(null=True, blank=True)
    # Dalla specifica Endpoint Security 1.5.2 (letture del 17/12/2026).
    cifratura = models.PositiveSmallIntegerField(null=True, blank=True,
                                                 help_text="Attributo «encryption» di /devices (stessi codici di PROTEZIONE).")
    seriale_bios = models.CharField(max_length=120, blank=True, default="", db_index=True,
                                    help_text="Seriale del BIOS da /devices/{id}/hardwareinventory: prova forte per l'asset.")
    hardware_letto_il = models.DateTimeField(null=True, blank=True)
    rischio = models.PositiveSmallIntegerField(null=True, blank=True,
                                               help_text="device_risk_severity di /riskassessment/devicesrisk: 5, 20, 30, 40.")
    rischi = models.JSONField(default=dict, blank=True, help_text="Conteggi dei rischi per livello (risk_status_counters).")
    rischio_letto_il = models.DateTimeField(null=True, blank=True)

    RISCHIO = {0: "Non definito", 5: "Nessun rischio", 20: "Medio", 30: "Alto", 40: "Critico"}

    class Meta:
        ordering = ["host"]

    def __str__(self):
        return self.host_display or self.host

    @property
    def protezione_label(self):
        return self.PROTEZIONE.get(self.protezione, "Sconosciuta")

    @property
    def cifratura_label(self):
        return {1: "Cifrato", 2: "Non cifrato", 3: "In errore", 4: "Errore di installazione", 5: "Senza licenza",
                6: "Non disponibile"}.get(self.cifratura, "Nessuna informazione")

    @property
    def cifrato(self):
        """True/False solo quando WatchGuard Full Encryption dà uno stato (1-4); altrimenti None (modulo assente)."""
        if self.cifratura in (1,):
            return True
        if self.cifratura in (2, 3, 4):
            return False
        return None

    @property
    def rischio_label(self):
        return self.RISCHIO.get(self.rischio, "") if self.rischio is not None else ""

    @property
    def protetto(self):
        return self.protezione == 1 and self.motore_aggiornato is not False

    @property
    def mac_lista(self):
        return [m for m in self.mac.split() if m]


class WatchGuardRilevamento(models.Model):
    """Rilevamento della protezione su un PC (``/securityevents/{tipo}/export/1`` dell'API Endpoint Security).

    Scritto da ``services/watchguard_eventi.py``; uno per evento (``chiave`` = tipo + ``event_id`` o, senza id,
    l'impronta dei campi). Diventa anche un evento del SOC (``watchguard_rilevamento``) che apre o aggiorna
    l'alert del PC per quel tipo. Niente nomi di utente: solo PC, minaccia e cosa ha fatto la protezione.
    """

    TIPI = {1: "Malware", 2: "Programma potenzialmente indesiderato (PUP)", 3: "Programma bloccato", 4: "Exploit",
            9: "Phishing", 13: "URL malevolo", 15: "Tentativo di intrusione", 16: "Connessione bloccata",
            17: "Dispositivo bloccato", 18: "Indicatore di attacco (IOA)", 19: "Attacco di rete"}
    AZIONI = {0: "Consentito", 1: "In quarantena", 2: "Bloccato", 3: "Processo terminato", 4: "Ignorato", 5: "Disinfettato",
              6: "Eliminato", 7: "Ripristinato", 8: "Consentito da lista", 9: "Scrittura bloccata", 10: "In attesa dell'utente",
              11: "Disinstallato", 13: "Bloccato dopo l'avvio", 14: "Bloccato subito", 15: "Consentito dall'utente",
              16: "Rilevato, attende il riavvio", 17: "Consentito dall'amministratore", 21: "Processo sospeso",
              1009: "Segnalato", 1010: "Tolto dalla quarantena", 1011: "Rinominato", 1012: "URL bloccato"}

    chiave = models.CharField(max_length=64, unique=True)
    tipo = models.PositiveSmallIntegerField(db_index=True)
    event_id = models.CharField(max_length=120, blank=True, default="")
    device_id = models.CharField(max_length=120, blank=True, default="", db_index=True)
    host = models.CharField(max_length=255, db_index=True, help_text="Nome normalizzato (minuscolo, senza dominio).")
    host_display = models.CharField(max_length=255, blank=True, default="")
    hub_asset = models.ForeignKey("assets.Asset", on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="watchguard_rilevamenti")
    ip = models.CharField(max_length=64, blank=True, default="")
    quando = models.DateTimeField(null=True, blank=True, db_index=True)
    nome = models.CharField(max_length=500, blank=True, default="", help_text="Minaccia, regola o dispositivo.")
    percorso = models.CharField(max_length=1000, blank=True, default="")
    azione = models.IntegerField(null=True, blank=True)
    dettaglio = models.JSONField(default=dict, blank=True)
    letto_il = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-quando", "-pk"]
        indexes = [models.Index(fields=["host", "quando"], name="sec_wg_ril_host_quando")]

    def __str__(self):
        return f"{self.host}: {self.tipo_label} {self.nome}"

    @property
    def tipo_label(self):
        return self.TIPI.get(self.tipo, f"Tipo {self.tipo}")

    @property
    def azione_label(self):
        return self.AZIONI.get(self.azione, "") if self.azione is not None else ""


class WatchGuardLicenza(models.Model):
    """Licenze dei prodotti Endpoint Security dell'account (``/licenses``): usate, libere, scadenza."""

    TIPI = {1: "Definitiva", 2: "Prova", 3: "Beta", 4: "Non rivendibile"}

    prodotto_id = models.IntegerField()
    tipo_licenza = models.PositiveSmallIntegerField(null=True, blank=True)
    nome = models.CharField(max_length=255, blank=True, default="")
    assegnate = models.IntegerField(null=True, blank=True)
    libere = models.IntegerField(null=True, blank=True)
    pc_senza_licenza = models.IntegerField(null=True, blank=True)
    scadenza = models.DateField(null=True, blank=True)
    presente = models.BooleanField(default=True)
    letto_il = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["scadenza", "nome"]
        constraints = [models.UniqueConstraint(fields=["prodotto_id", "tipo_licenza"], name="sec_wg_licenza_uniq")]

    def __str__(self):
        return self.nome or f"Prodotto {self.prodotto_id}"

    @property
    def tipo_label(self):
        return self.TIPI.get(self.tipo_licenza, "")

    @property
    def giorni_alla_scadenza(self):
        return (self.scadenza - timezone.localdate()).days if self.scadenza else None


class ThreatSyncIncidente(models.Model):
    """Incidente di WatchGuard ThreatSync (XDR) letto dall'API «ThreatSync Management», sola lettura
    (``services/threatsync_api.py``). Lo stato si cambia dalla console di WatchGuard Cloud."""

    STATI = {"new": "Nuovo", "read": "Letto", "closed": "Chiuso"}
    GRAVITA = {"low": "Bassa", "medium": "Media", "high": "Alta", "critical": "Critica"}

    incident_id = models.CharField(max_length=120, unique=True)
    categoria = models.CharField(max_length=120, blank=True, default="")
    tipo = models.CharField(max_length=200, blank=True, default="")
    creato_il = models.DateTimeField(null=True, blank=True, db_index=True)
    punteggio = models.IntegerField(null=True, blank=True)
    gravita = models.CharField(max_length=20, blank=True, default="")
    descrizione = models.TextField(blank=True, default="")
    rimediato = models.BooleanField(null=True, blank=True)
    stato = models.CharField(max_length=20, blank=True, default="", db_index=True)
    aggiornato_il = models.DateTimeField(null=True, blank=True)
    aggiornato_da = models.CharField(max_length=20, blank=True, default="", help_text="«sistema» o «operatore»: niente nomi")
    host = models.CharField(max_length=255, blank=True, default="", db_index=True)
    host_display = models.CharField(max_length=255, blank=True, default="")
    ip = models.CharField(max_length=64, blank=True, default="")
    hub_asset = models.ForeignKey("assets.Asset", on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="threatsync_incidenti", db_index=False)
    entita = models.JSONField(default=list, blank=True)
    azioni = models.JSONField(default=list, blank=True)
    ai_sintesi = models.JSONField(default=dict, blank=True)
    ai_letta_il = models.DateTimeField(null=True, blank=True)
    letto_il = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-creato_il"]
        verbose_name = "Incidente ThreatSync"
        verbose_name_plural = "Incidenti ThreatSync"

    def __str__(self):
        return f"{self.incident_id} {self.tipo}"[:120]

    @property
    def stato_label(self):
        return self.STATI.get(self.stato, self.stato or "—")

    @property
    def gravita_label(self):
        return self.GRAVITA.get(self.gravita, self.gravita or "—")

    @property
    def aperto(self):
        return self.stato != "closed"


class FireboxReportRiga(models.Model):
    """Una voce di una classifica del Firebox (API «Firebox Reports», ``services/firebox_reports_api.py``):
    per giorno, vista (``top_blocked_…``) ed eventuale filtro (client di una voce botnet/malware)."""

    giorno = models.DateField()
    report = models.CharField(max_length=20, default="security")
    vista = models.CharField(max_length=60)
    filtro = models.CharField(max_length=60, blank=True, default="")
    filtro_valore = models.CharField(max_length=255, blank=True, default="")
    posizione = models.PositiveIntegerField(default=0)
    nome = models.CharField(max_length=500)
    dettaglio = models.CharField(max_length=500, blank=True, default="")
    connessioni = models.BigIntegerField(null=True, blank=True)
    byte = models.BigIntegerField(null=True, blank=True)
    letto_il = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["giorno", "vista", "posizione"]
        indexes = [models.Index(fields=["giorno", "report", "vista"], name="sec_fbx_rep_giorno_vista")]
        verbose_name = "Voce di report del Firebox"
        verbose_name_plural = "Voci di report del Firebox"

    def __str__(self):
        return f"{self.giorno} {self.vista} {self.nome}"[:120]


class WatchGuardPatch(models.Model):
    """Patch pubblicata e non ancora installata su un PC (WatchGuard Patch Management, ``patchavailability``).

    Quando la patch non compare più nella lettura diventa ``presente=False`` con ``chiusa_il``: installata
    o non più necessaria. ``esito`` arriva dai task di installazione (``tasks`` di tipo 6).
    """

    CRITICITA = {101: "Altro", 201: "Critica", 202: "Importante", 203: "Moderata", 204: "Bassa", 205: "Non specificata",
                 301: "Service pack"}
    DISPONIBILITA = {1: "Da installare", 2: "Da aggiungere al repository", 3: "Nel repository", 4: "Attende il riavvio"}
    ESITI = {1: "Installata", 2: "Attende il riavvio", 3: "Errore di download", 4: "Errore di installazione",
             5: "Era già installata", 6: "Disinstallata", 7: "Errore di disinstallazione", 8: "Errore di download manuale"}
    ESITI_ERRORE = (3, 4, 7, 8)

    device_id = models.CharField(max_length=120, db_index=True)
    patch_id = models.CharField(max_length=120)
    host = models.CharField(max_length=255, db_index=True)
    host_display = models.CharField(max_length=255, blank=True, default="")
    hub_asset = models.ForeignKey("assets.Asset", on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="watchguard_patch")
    nome = models.CharField(max_length=500)
    programma = models.CharField(max_length=255, blank=True, default="")
    versione = models.CharField(max_length=120, blank=True, default="")
    produttore = models.CharField(max_length=255, blank=True, default="")
    rilasciata_il = models.DateField(null=True, blank=True)
    criticita = models.PositiveSmallIntegerField(null=True, blank=True)
    di_sistema = models.BooleanField(default=False)
    disponibilita = models.PositiveSmallIntegerField(null=True, blank=True)
    cve = models.TextField(blank=True, default="", help_text="CVE della patch come «|CVE-1|CVE-2|» (ricerca con contains).")
    kb = models.CharField(max_length=12, blank=True, default="", db_index=True,
                          help_text="Articolo Microsoft (es. KB5134133) ricavato da nome o file: services/patch_kb.py.")
    download_url = models.CharField(max_length=1000, blank=True, default="")
    nome_file = models.CharField(max_length=255, blank=True, default="")
    riavvio_automatico = models.BooleanField(null=True, blank=True)
    esito = models.PositiveSmallIntegerField(null=True, blank=True)
    esito_il = models.DateTimeField(null=True, blank=True)
    presente = models.BooleanField(default=True, db_index=True)
    vista_il = models.DateTimeField(default=timezone.now)
    chiusa_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["host", "nome"]
        constraints = [models.UniqueConstraint(fields=["device_id", "patch_id"], name="sec_wg_patch_uniq")]

    def __str__(self):
        return f"{self.host}: {self.nome}"

    @property
    def criticita_label(self):
        return self.CRITICITA.get(self.criticita, "")

    @property
    def disponibilita_label(self):
        return self.DISPONIBILITA.get(self.disponibilita, "")

    @property
    def esito_label(self):
        return self.ESITI.get(self.esito, "")

    @property
    def esito_errore(self):
        return self.esito in self.ESITI_ERRORE

    @property
    def cve_lista(self):
        return [c for c in self.cve.split("|") if c]


class MicrosoftKbSostituzione(models.Model):
    """«La KB ``kb`` sostituisce ``sostituita``» dal Security Update Guide di Microsoft (API CVRF, campo Supercedence).

    Letta da ``services/patch_kb.py``: dice quando una patch mancante è già compresa in una più recente.
    """

    kb = models.CharField(max_length=12, db_index=True)
    sostituita = models.CharField(max_length=12, db_index=True)
    mese = models.CharField(max_length=12, help_text="Documento CVRF da cui viene (es. 2026-Oct).")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["kb", "sostituita"], name="sec_ms_kb_sost_uniq")]

    def __str__(self):
        return f"{self.kb} sostituisce {self.sostituita}"


class MicrosoftCvrfMese(models.Model):
    """Documenti mensili CVRF già letti: si riscaricano solo quando Microsoft li aggiorna."""

    mese = models.CharField(max_length=12, unique=True)
    aggiornato_il = models.DateTimeField(null=True, blank=True, help_text="CurrentReleaseDate di Microsoft.")
    letto_il = models.DateTimeField(null=True, blank=True)
    sostituzioni = models.PositiveIntegerField(default=0)

    def __str__(self):
        return self.mese


class WatchGuardPatchGiorno(models.Model):
    """Fotografia giornaliera delle patch mancanti (``services/patch_sla.py``): l'andamento nel tempo.

    Scritta a ogni lettura delle patch WatchGuard (l'ultima del giorno vince). Le patch chiuse per
    settimana si ricavano da ``WatchGuardPatch.chiusa_il``; le mancanti di un giorno passato no, per
    questo si fotografano qui.
    """

    giorno = models.DateField(unique=True)
    mancanti = models.PositiveIntegerField(default=0)
    pc = models.PositiveIntegerField(default=0)
    critiche = models.PositiveIntegerField(default=0)
    kev = models.PositiveIntegerField(default=0)
    oltre_termine = models.PositiveIntegerField(default=0)
    letto_il = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-giorno"]

    def __str__(self):
        return f"{self.giorno}: {self.mancanti} patch mancanti"


class WatchGuardAggiornamento(models.Model):
    """Aggiornamento di sistema (KB, service pack) installato su un PC, come lo elenca WatchGuard nell'inventario
    software (``softwareinventory`` con ``is_patch``). Non è un programma: non entra nell'inventario né nelle CVE.
    Le righe di un PC si sostituiscono a ogni lettura riuscita di quel PC."""

    host = models.CharField(max_length=255, db_index=True, help_text="Nome normalizzato (minuscolo, senza dominio).")
    nome = models.CharField(max_length=500)
    versione = models.CharField(max_length=120, blank=True, default="")
    produttore = models.CharField(max_length=255, blank=True, default="")
    installato_il = models.DateField(null=True, blank=True)
    letto_il = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["host", "-installato_il", "nome"]

    def __str__(self):
        return f"{self.host}: {self.nome}"


class PosturaGiorno(models.Model):
    """Indice di postura di un PC in un giorno (``services.postura``): una fotografia per notte, per l'andamento."""

    giorno = models.DateField(db_index=True)
    pc = models.CharField(max_length=255, help_text="Nome normalizzato (minuscolo, senza dominio).")
    nome = models.CharField(max_length=255, blank=True, default="")
    punteggio = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["pc", "giorno"]
        constraints = [models.UniqueConstraint(fields=["giorno", "pc"], name="sec_postura_giorno_pc")]
        indexes = [models.Index(fields=["pc", "giorno"], name="sec_postura_pc_giorno_idx")]

    def __str__(self):
        return f"{self.pc} {self.giorno}: {self.punteggio}"


class WatchGuardTask(models.Model):
    """Task di installazione patch lanciato dalla console WatchGuard (``tasks`` di tipo 6): lo storico resta qui.

    WatchGuard tiene i task finché qualcuno non li cancella dalla console; il SOC li conserva comunque,
    con l'esito per PC in ``WatchGuardTaskEsito``. ``completo`` = tutti i PC hanno un esito e l'ultima
    esecuzione è abbastanza vecchia da non cambiare più: il task non si rilegge.
    """

    task_id = models.CharField(max_length=120, unique=True)
    nome = models.CharField(max_length=500, blank=True, default="")
    creato_il = models.DateTimeField(null=True, blank=True)
    ultimo_job_il = models.DateTimeField(null=True, blank=True, db_index=True)
    pc = models.PositiveIntegerField(default=0)
    riuscite = models.PositiveIntegerField(default=0)
    errori = models.PositiveIntegerField(default=0)
    in_attesa = models.PositiveIntegerField(default=0)
    completo = models.BooleanField(default=False)
    letto_il = models.DateTimeField(default=timezone.now)
    # Verifica dopo la fine del task: patch e software riletti da WatchGuard → ricalcolo CVE e chiusura con prove.
    verifica_il = models.DateTimeField(null=True, blank=True)
    verifica = models.JSONField(default=dict, blank=True,
                                help_text="{stato: fatta|saltata|errore, motivo, software: {...}, patch: {...}}")

    class Meta:
        ordering = ["-ultimo_job_il", "-pk"]

    @property
    def verifica_label(self):
        stato = (self.verifica or {}).get("stato")
        return {"fatta": "Patch e software riletti", "saltata": "Verifica saltata", "errore": "Verifica non riuscita"}.get(stato, "")

    def __str__(self):
        return self.nome or self.task_id


class WatchGuardTaskEsito(models.Model):
    """Esito di un task di installazione su un PC per una patch (``tasks/6/{id}/jobs/{job}/results``)."""

    task = models.ForeignKey(WatchGuardTask, on_delete=models.CASCADE, related_name="esiti")
    job_id = models.CharField(max_length=120)
    job_il = models.DateTimeField(null=True, blank=True)
    device_id = models.CharField(max_length=120, blank=True, default="")
    host = models.CharField(max_length=255, db_index=True)
    host_display = models.CharField(max_length=255, blank=True, default="")
    hub_asset = models.ForeignKey("assets.Asset", on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="watchguard_task_esiti")
    patch_nome = models.CharField(max_length=500, blank=True, default="")
    esito = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Vuoto = il PC non ha ancora risposto.")
    esito_il = models.DateTimeField(null=True, blank=True)
    letto_il = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["host", "patch_nome"]
        constraints = [models.UniqueConstraint(fields=["task", "job_id", "host", "patch_nome"], name="sec_wg_task_esito_uniq")]
        # Di copertura per cve_chiusura._task_delle_patch (decine di migliaia di letture a settimana): data
        # dell'esito e task stanno nell'indice (SQL Server; altrove «include» è ignorato).
        indexes = [models.Index(fields=["host", "patch_nome", "esito"], include=["esito_il", "task"], name="sec_wg_esito_pc_patch_cop")]

    def __str__(self):
        return f"{self.host}: {self.patch_nome} ({self.esito_label or 'in attesa'})"

    @property
    def esito_label(self):
        return WatchGuardPatch.ESITI.get(self.esito, "")

    @property
    def esito_errore(self):
        return self.esito in WatchGuardPatch.ESITI_ERRORE


class DefenderVulnerabilita(models.Model):
    """CVE che Microsoft Defender vede su un PC (``vulnerabilities/machinesVulnerabilities``).

    Serve da confronto con il calcolo del SOC (NVD + inventario): non apre alert né ticket.
    Una riga per (PC, CVE, prodotto, versione); le righe non più lette vengono cancellate.
    """

    host = models.CharField(max_length=255, db_index=True)
    host_display = models.CharField(max_length=255, blank=True, default="")
    cve_id = models.CharField(max_length=32, db_index=True)
    prodotto = models.CharField(max_length=255, blank=True, default="")
    produttore = models.CharField(max_length=255, blank=True, default="")
    versione = models.CharField(max_length=120, blank=True, default="")
    kb = models.CharField(max_length=40, blank=True, default="", help_text="KB Microsoft che la corregge, se c'è.")
    severita = models.CharField(max_length=20, blank=True, default="")
    letta_il = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["host", "cve_id"]
        constraints = [models.UniqueConstraint(fields=["host", "cve_id", "prodotto", "versione"], name="sec_def_vuln_uniq")]

    def __str__(self):
        return f"{self.host}: {self.cve_id}"


class SecurityLetturaLog(models.Model):
    """Un giro di una lettura automatica (WatchGuard, Defender, Entra, Intune, NVD, switch…): quando, chi, cosa ha letto.

    Scritto da ``services.letture`` sia per i giri pianificati sia per «Esegui ora». I giri pianificati
    con la lettura spenta non si registrano (sarebbero rumore ogni 15 minuti). Si tengono gli ultimi
    ``letture.TENUTI`` giri per lettura.
    """

    CODA = "coda"
    IN_CORSO = "in_corso"
    OK = "ok"
    PARZIALE = "parziale"
    ERRORE = "errore"
    SPENTA = "spenta"
    STATI = [(CODA, "In coda"), (IN_CORSO, "In corso"), (OK, "Riuscita"), (PARZIALE, "Riuscita in parte"),
             (ERRORE, "Non riuscita"), (SPENTA, "Spenta")]

    codice = models.CharField(max_length=40, db_index=True)
    stato = models.CharField(max_length=10, choices=STATI, default=CODA)
    manuale = models.BooleanField(default=False)
    utente = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    avviata_il = models.DateTimeField(default=timezone.now, db_index=True)
    finita_il = models.DateTimeField(null=True, blank=True)
    riepilogo = models.JSONField(default=dict, blank=True)
    messaggio = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-avviata_il"]
        indexes = [models.Index(fields=["codice", "avviata_il"], name="sec_lettura_cod_idx")]

    def __str__(self):
        return f"{self.codice} {self.avviata_il:%d/%m %H:%M} {self.stato}"

    @property
    def durata_s(self):
        if not self.finita_il:
            return None
        return max(0, round((self.finita_il - self.avviata_il).total_seconds()))


class SecurityPropostaAi(models.Model):
    """Proposta dell'AI locale su un caso «da verificare» del calcolo CVE: mai una decisione.

    Due tipi: ``cpe`` (a quale CPE collegare un software dell'inventario, o «non applicabile») ed
    ``esito`` (per una coppia CVE/PC che il motore non sa giudicare: impatta, non impatta o resta da
    verificare). Una persona la **accetta** o la **rifiuta** dalle pagine «Software e CPE» e scheda CVE;
    accettare passa dallo stesso percorso della conferma a mano (audit e ricalcolo). Una riga per caso
    (``chiave``): una proposta rifiutata non viene rifatta finché i dati del caso (``contesto_hash``)
    non cambiano; una proposta il cui caso non esiste più diventa «superata».
    """

    TIPO_CPE = "cpe"
    TIPO_ESITO = "esito"
    # Due nomi dello stesso programma da fonti diverse (WatchGuard / Defender): ``vendor``+``product`` = nome
    # di Defender, ``proposta`` = «vendor|prodotto» di WatchGuard. Accettata = alias (services.software_doppioni).
    TIPO_DOPPIONE = "doppione"
    TIPI = [(TIPO_CPE, "Collegamento CPE"), (TIPO_ESITO, "Esito CVE su un PC"), (TIPO_DOPPIONE, "Stesso programma da due fonti")]

    APERTA = "aperta"
    ACCETTATA = "accettata"
    RIFIUTATA = "rifiutata"
    SUPERATA = "superata"
    # Risposta dell'AI scartata dal controllo (CPE fuori elenco, versioni inventate, confidenza bassa):
    # non si mostra e non si rifà finché i dati del caso (``contesto_hash``) non cambiano.
    SCARTATA = "scartata"
    STATI = [(APERTA, "Da decidere"), (ACCETTATA, "Accettata"), (RIFIUTATA, "Rifiutata"), (SUPERATA, "Superata"),
             (SCARTATA, "Scartata dal controllo")]

    # Valori di ``proposta``: per ``cpe`` un «vendor:product» fra i candidati, NON_APPLICABILE o DA_VERIFICARE;
    # per ``esito`` IMPATTA, NON_IMPATTA o DA_VERIFICARE.
    NON_APPLICABILE = "non_applicabile"
    DA_VERIFICARE = "da_verificare"
    IMPATTA = "impatta"
    NON_IMPATTA = "non_impatta"

    tipo = models.CharField(max_length=8, choices=TIPI, db_index=True)
    chiave = models.CharField(max_length=300, unique=True)
    vendor = models.CharField(max_length=120, blank=True, default="")
    product = models.CharField(max_length=160, blank=True, default="")
    cve = models.ForeignKey(SecurityCveRecord, on_delete=models.CASCADE, null=True, blank=True, related_name="proposte_ai")
    host = models.CharField(max_length=255, blank=True, default="")
    versione = models.CharField(max_length=120, blank=True, default="")
    proposta = models.CharField(max_length=300)
    motivazione = models.TextField(blank=True, default="")
    confidenza = models.PositiveSmallIntegerField(default=0)
    candidati = models.JSONField(default=list, blank=True)
    contesto_hash = models.CharField(max_length=64, blank=True, default="")
    modello = models.CharField(max_length=160, blank=True, default="")
    stato = models.CharField(max_length=10, choices=STATI, default=APERTA, db_index=True)
    creata_il = models.DateTimeField(default=timezone.now)
    decisa_il = models.DateTimeField(null=True, blank=True)
    decisa_da = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-creata_il"]
        indexes = [models.Index(fields=["tipo", "stato"], name="sec_prop_ai_tipo_stato_idx")]

    def __str__(self):
        return f"{self.tipo} {self.chiave}: {self.proposta} ({self.stato})"

    @property
    def proposta_label(self):
        return {
            self.NON_APPLICABILE: "Non applicabile", self.DA_VERIFICARE: "Resta da verificare",
            self.IMPATTA: "Impatta", self.NON_IMPATTA: "Non impatta",
        }.get(self.proposta, self.proposta)

    @property
    def doppione_watchguard(self):
        """(produttore, prodotto) di WatchGuard per una proposta «doppione» (``proposta`` = «vendor|prodotto»)."""
        vendor, _sep, product = (self.proposta or "").partition("|")
        return vendor, product

    @property
    def applicabile(self):
        """«Accetta» ha un effetto solo se l'AI ha preso posizione (non su «resta da verificare»)."""
        return self.proposta != self.DA_VERIFICARE


class SecurityAlertProposta(models.Model):
    """Proposta di chiusura dell'AI locale per un alert aperto, calcolata in automatico (``services.ai_proposte``).

    Il portale raccoglie le prove dai report arrivati dopo l'alert (stesso PC, utente, IP, job, CVE) e le
    decisioni passate di chi gestisce il SOC; l'AI propone l'esito citando le prove. La persona conferma,
    corregge o scarta: ogni decisione insegna. Quando per lo stesso tipo di alert e lo stesso esito le
    ultime N proposte sono state tutte confermate, le successive chiudono da sole (``chiusa_auto``);
    riaprire un alert chiuso così (``annullata``) toglie la fiducia a quel tipo finché non la riguadagna.
    """

    APERTA = "aperta"
    CONFERMATA = "confermata"
    CORRETTA = "corretta"
    SCARTATA = "scartata"
    CHIUSA_AUTO = "chiusa_auto"
    ANNULLATA = "annullata"
    SUPERATA = "superata"
    # Risposta dell'AI non utilizzabile (non in JSON, esito non previsto): non è una decisione di una
    # persona (non tocca la fiducia) e l'alert non si richiede finché il contesto non cambia.
    NON_VALIDA = "non_valida"
    STATI = [
        (APERTA, "Da confermare"), (CONFERMATA, "Confermata"), (CORRETTA, "Chiusa con un altro esito"),
        (SCARTATA, "Scartata"), (CHIUSA_AUTO, "Chiusa in automatico"), (ANNULLATA, "Chiusura automatica annullata"),
        (SUPERATA, "Superata"), (NON_VALIDA, "Risposta dell'AI non valida"),
    ]
    # Esiti come in ``alert_lifecycle``; «aperto» = le prove non bastano per chiudere.
    ESITI = [
        ("resolved", "Risolto"), ("not_relevant", "Non rilevante"), ("accepted_risk", "Rischio accettato"),
        ("false_positive", "Falso positivo"), ("aperto", "Lasciare aperto"),
    ]

    alert = models.ForeignKey(SecurityAlert, on_delete=models.CASCADE, related_name="proposte_ai")
    schema = models.CharField(max_length=200, db_index=True)  # «sorgente|tipo di evento»: cosa impara
    schema_label = models.CharField(max_length=255, blank=True, default="")
    impronta = models.CharField(max_length=64, blank=True, default="", db_index=True)
    esito = models.CharField(max_length=16, choices=ESITI)
    motivo = models.TextField(blank=True, default="")
    prove = models.JSONField(default=list, blank=True)  # le righe di prova citate dall'AI
    confidenza = models.PositiveSmallIntegerField(default=0)
    contesto_hash = models.CharField(max_length=64, blank=True, default="")
    modello = models.CharField(max_length=160, blank=True, default="")
    stato = models.CharField(max_length=12, choices=STATI, default=APERTA, db_index=True)
    esito_deciso = models.CharField(max_length=16, blank=True, default="")
    nota = models.TextField(blank=True, default="")  # perché è stata scartata, corretta o riaperta
    decisa_da = models.CharField(max_length=120, blank=True, default="")
    decisa_il = models.DateTimeField(null=True, blank=True)
    creata_il = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-creata_il"]
        indexes = [models.Index(fields=["schema", "stato"], name="sec_alert_prop_schema_idx")]

    def __str__(self):
        return f"Alert #{self.alert_id}: {self.esito} ({self.stato})"

    @property
    def esito_label(self):
        return dict(self.ESITI).get(self.esito, self.esito)

    @property
    def esito_deciso_label(self):
        return dict(self.ESITI).get(self.esito_deciso, self.esito_deciso)


# --- ISO 27001 5.24-5.28 e 8.13: riesame degli incidenti, azioni correttive, prove di ripristino ------


class SecurityIncidentReview(models.Model):
    """Lezioni apprese di un incidente (ISO 27001 5.27): senza, l'incidente chiuso resta «Riesame mancante»."""

    incident = models.OneToOneField(SecurityIncident, on_delete=models.CASCADE, related_name="riesame")
    causa = models.TextField(help_text="Perché è successo (causa radice).")
    cosa_ha_funzionato = models.TextField(blank=True, default="")
    cosa_migliorare = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Riesame {self.incident.code or self.incident_id}"


class SecurityCorrectiveAction(models.Model):
    """Azione correttiva nata dal riesame di un incidente, con responsabile e scadenza."""

    incident = models.ForeignKey(SecurityIncident, on_delete=models.CASCADE, related_name="azioni_correttive")
    titolo = models.CharField(max_length=255)
    responsabile = models.CharField(max_length=150, blank=True, default="")
    scadenza = models.DateField(db_index=True)
    fatta_il = models.DateTimeField(null=True, blank=True)
    fatta_da = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    note = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["fatta_il", "scadenza", "id"]

    def __str__(self):
        return self.titolo

    @property
    def scaduta(self):
        return self.fatta_il is None and self.scadenza < timezone.localdate()


class BackupRestoreTest(models.Model):
    """Prova di ripristino di un backup (ISO 27001 8.13): data, sistema, cosa è stato ripristinato, esito."""

    ESITO_OK = "ok"
    ESITO_KO = "ko"
    ESITI = [(ESITO_OK, "Riuscita"), (ESITO_KO, "Fallita")]

    data = models.DateField(default=timezone.localdate, db_index=True)
    sistema = models.CharField(max_length=200, help_text="Server, PC o servizio ripristinato.")
    job = models.CharField(max_length=255, blank=True, default="")
    cosa_ripristinato = models.TextField(help_text="File, cartelle, macchina intera, database…")
    esito = models.CharField(max_length=4, choices=ESITI, default=ESITO_OK, db_index=True)
    durata_minuti = models.PositiveIntegerField(null=True, blank=True)
    eseguito_da = models.CharField(max_length=150, blank=True, default="")
    note = models.TextField(blank=True, default="")
    allegato = models.FileField(upload_to="security/ripristini/%Y/", blank=True)
    alert = models.ForeignKey(SecurityAlert, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-data", "-id"]

    def __str__(self):
        return f"{self.data} {self.sistema} ({self.get_esito_display()})"


def _percorso_pacchetto_iso(instance, filename):
    return f"security/iso27001/{instance.periodo_dal:%Y}/{filename}"


class SecurityPacchettoIso(models.Model):
    """Pacchetto mensile di evidenze ISO/IEC 27001 del SOC: il PDF, la sua impronta e chi l'ha generato.

    Scritto da ``services.iso_pacchetto`` il giorno 1 di ogni mese (lettura ``pacchetto_iso``) e da
    «Genera ora» nella pagina Conformità ISO 27001. Il file sta nello storage privato; l'impronta SHA-256
    finisce anche nell'audit del portale, così il PDF conservato si può confrontare con quello generato.
    """

    periodo_dal = models.DateField(db_index=True)
    periodo_al = models.DateField()
    file = models.FileField(
        upload_to=_percorso_pacchetto_iso, max_length=500,
        storage=PrivateAttachmentStorage(download_hint="Scarica da SOC › Report › Conformità ISO 27001."),
    )
    sha256 = models.CharField(max_length=64)
    generato_il = models.DateTimeField(default=timezone.now, db_index=True)
    generato_da = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    automatico = models.BooleanField(default=False)
    riepilogo = models.JSONField(default=dict, blank=True)  # conteggi per stato e controlli non conformi
    copia_esito = models.CharField(max_length=500, blank=True, default="")  # copia su SharePoint, se accesa

    class Meta:
        ordering = ["-periodo_dal", "-generato_il"]
        verbose_name = "Pacchetto evidenze ISO 27001"
        verbose_name_plural = "Pacchetti evidenze ISO 27001"

    def __str__(self):
        return f"Evidenze ISO 27001 {self.periodo_dal:%Y-%m-%d} – {self.periodo_al:%Y-%m-%d}"

    @property
    def nome_file(self):
        return f"evidenze-soc-iso27001-{self.periodo_dal:%Y%m%d}-{self.periodo_al:%Y%m%d}.pdf"


# --- Persone: account e gruppi di Microsoft 365 (scheda utente del SOC) -------------------------

class UtenteM365(models.Model):
    """Fotografia di un account di Microsoft Entra ID (Graph, sola lettura) con la gestione del SOC.

    I campi letti da Microsoft si aggiornano a ogni giro della lettura ``utenti_m365``
    (``services.persone_m365``); ``tipo``/``responsabile``/``etichette``/``nota`` e
    l'abbinamento manuale all'anagrafica sono del SOC e la lettura non li tocca.
    """

    TIPO_PERSONA = "persona"
    TIPO_CONDIVISA = "condivisa"
    TIPO_SERVIZIO = "servizio"
    TIPO_ESTERNO = "esterno"
    TIPO_DA_CLASSIFICARE = "da_classificare"
    TIPI = [
        (TIPO_PERSONA, "Dipendente"),
        (TIPO_CONDIVISA, "Casella condivisa o sala"),
        (TIPO_SERVIZIO, "Account di servizio"),
        (TIPO_ESTERNO, "Esterno (ospite)"),
        (TIPO_DA_CLASSIFICARE, "Da classificare"),
    ]

    entra_id = models.CharField(max_length=64, unique=True)
    nome = models.CharField(max_length=255, blank=True, default="")
    upn = models.CharField(max_length=255, blank=True, default="", db_index=True)
    email = models.CharField(max_length=255, blank=True, default="", db_index=True)
    alias_mail = models.JSONField(default=list, blank=True)
    ospite = models.BooleanField(default=False)
    abilitato = models.BooleanField(default=True)
    reparto = models.CharField(max_length=200, blank=True, default="")
    qualifica = models.CharField(max_length=200, blank=True, default="")
    sede = models.CharField(max_length=200, blank=True, default="")
    azienda = models.CharField(max_length=200, blank=True, default="")
    telefono = models.CharField(max_length=80, blank=True, default="")
    cellulare = models.CharField(max_length=80, blank=True, default="")
    creato_il = models.DateTimeField(null=True, blank=True)
    ultimo_accesso = models.DateTimeField(null=True, blank=True)
    password_cambiata_il = models.DateTimeField(null=True, blank=True)
    licenze = models.JSONField(default=list, blank=True)
    da_ad = models.BooleanField(default=False, help_text="Sincronizzato da Active Directory (Entra Connect).")
    ad_sam = models.CharField(max_length=150, blank=True, default="")
    mfa_registrato = models.BooleanField(null=True, blank=True)
    mfa_metodi = models.JSONField(default=list, blank=True)
    amministratore = models.BooleanField(null=True, blank=True)
    anagrafica_id = models.IntegerField(null=True, blank=True, db_index=True)
    anagrafica_nome = models.CharField(max_length=255, blank=True, default="")
    cessato_il = models.DateField(null=True, blank=True)
    abbinamento_manuale = models.BooleanField(default=False)
    tipo = models.CharField(max_length=20, choices=TIPI, default=TIPO_DA_CLASSIFICARE, db_index=True)
    tipo_manuale = models.BooleanField(default=False)
    responsabile = models.CharField(max_length=255, blank=True, default="")
    etichette = models.CharField(max_length=255, blank=True, default="")
    nota = models.TextField(blank=True, default="")
    presente = models.BooleanField(default=True, db_index=True)
    visto_il = models.DateTimeField(null=True, blank=True)
    sparito_il = models.DateTimeField(null=True, blank=True)
    # Spazio usato (report di utilizzo di Microsoft 365, Reports.Read.All): MB e limite di invio.
    casella_mb = models.FloatField(null=True, blank=True)
    casella_limite_mb = models.FloatField(null=True, blank=True)
    casella_elementi = models.IntegerField(null=True, blank=True)
    onedrive_mb = models.FloatField(null=True, blank=True)
    onedrive_limite_mb = models.FloatField(null=True, blank=True)
    onedrive_file = models.IntegerField(null=True, blank=True)
    onedrive_attivita_il = models.DateField(null=True, blank=True, help_text="Ultima attività su OneDrive (report di utilizzo).")
    spazio_letto_il = models.DateTimeField(null=True, blank=True)
    # Regole della posta in arrivo che inoltrano fuori dall'azienda (MailboxSettings.Read):
    # [{"regola": nome, "azione": "inoltro"|"reindirizzamento"|"inoltro come allegato", "a": [indirizzi esterni]}].
    inoltri_esterni = models.JSONField(default=list, blank=True)
    inoltri_letti_il = models.DateTimeField(null=True, blank=True)
    # Uscita del dipendente: voci segnate a mano {"voce": {"stato": "fatto"|"non_serve", "da": nome, "il": "gg/mm/aaaa"}}.
    uscita_conferme = models.JSONField(default=dict, blank=True)
    # MOD.177: la casella (di solito condivisa) compare nel foglio con chi la usa, scelto a mano
    # (i permessi delle caselle condivise non sono esposti da Graph); quali alias mostrare.
    nel_mod177 = models.BooleanField(default=False)
    mod177_usata_da = models.ManyToManyField("self", symmetrical=False, blank=True, related_name="mod177_caselle")
    mod177_alias = models.JSONField(default=list, blank=True)
    aggiornato_il = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "Account Microsoft 365"
        verbose_name_plural = "Account Microsoft 365"

    def __str__(self):
        return self.nome or self.upn or self.entra_id

    @property
    def etichette_lista(self):
        return [e.strip() for e in (self.etichette or "").split(",") if e.strip()]

    @property
    def giorni_senza_accesso(self):
        rif = self.ultimo_accesso or self.creato_il
        if not rif:
            return None
        return (timezone.localdate() - timezone.localtime(rif).date()).days

    @staticmethod
    def _percento(usato, limite):
        if usato is None or not limite:
            return None
        return min(100, round(usato * 100 / limite))

    @staticmethod
    def _gb(mb):
        if mb is None:
            return ""
        if mb >= 1024 * 1024:
            return f"{mb / (1024 * 1024):.1f} TB".replace(".0 ", " ").replace(".", ",")
        if mb >= 1024:
            return f"{mb / 1024:.1f} GB".replace(".0 ", " ").replace(".", ",")
        return f"{mb:.0f} MB"

    @property
    def casella_testo(self):
        return self._gb(self.casella_mb) + (f" su {self._gb(self.casella_limite_mb)}" if self.casella_limite_mb else "")

    @property
    def onedrive_testo(self):
        return self._gb(self.onedrive_mb) + (f" su {self._gb(self.onedrive_limite_mb)}" if self.onedrive_limite_mb else "")

    @property
    def casella_percento(self):
        return self._percento(self.casella_mb, self.casella_limite_mb)

    @property
    def onedrive_percento(self):
        return self._percento(self.onedrive_mb, self.onedrive_limite_mb)


class GruppoM365(models.Model):
    """Gruppo di Microsoft 365 / Exchange letto da Graph: liste di distribuzione, gruppi Microsoft 365
    (Teams, SharePoint), gruppi di sicurezza con e senza indirizzo mail."""

    TIPO_M365 = "m365"
    TIPO_DISTRIBUZIONE = "distribuzione"
    TIPO_SICUREZZA_MAIL = "sicurezza_mail"
    TIPO_SICUREZZA = "sicurezza"
    TIPI = [
        (TIPO_M365, "Gruppo Microsoft 365"),
        (TIPO_DISTRIBUZIONE, "Lista di distribuzione"),
        (TIPO_SICUREZZA_MAIL, "Sicurezza con mail"),
        (TIPO_SICUREZZA, "Sicurezza"),
    ]

    entra_id = models.CharField(max_length=64, unique=True)
    nome = models.CharField(max_length=255, blank=True, default="")
    email = models.CharField(max_length=255, blank=True, default="", db_index=True)
    descrizione = models.TextField(blank=True, default="")
    tipo = models.CharField(max_length=20, choices=TIPI, default=TIPO_SICUREZZA, db_index=True)
    dinamico = models.BooleanField(default=False)
    regola = models.TextField(blank=True, default="")
    visibilita = models.CharField(max_length=30, blank=True, default="")
    da_ad = models.BooleanField(default=False)
    team = models.BooleanField(default=False)
    creato_il = models.DateTimeField(null=True, blank=True)
    membri_n = models.PositiveIntegerField(default=0)
    esterni_n = models.PositiveIntegerField(default=0)
    proprietari = models.JSONField(default=list, blank=True)
    membri_letti = models.BooleanField(default=True, help_text="Falso se l'elenco dei membri non si è potuto leggere tutto.")
    nota = models.TextField(blank=True, default="")
    presente = models.BooleanField(default=True, db_index=True)
    visto_il = models.DateTimeField(null=True, blank=True)
    sparito_il = models.DateTimeField(null=True, blank=True)
    # Indirizzi in più del gruppo (proxyAddresses «smtp:», senza il principale).
    alias_mail = models.JSONField(default=list, blank=True)
    # MOD.177 «E-mail gruppi e liste distribuzione»: il gruppo compare nel foglio; quali alias mostrare.
    nel_mod177 = models.BooleanField(default=False)
    mod177_alias = models.JSONField(default=list, blank=True)
    aggiornato_il = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "Gruppo Microsoft 365"
        verbose_name_plural = "Gruppi Microsoft 365"

    def __str__(self):
        return self.nome or self.email or self.entra_id


class MembroGruppoM365(models.Model):
    """Un membro diretto di un gruppo (utente, gruppo annidato, contatto o dispositivo)."""

    gruppo = models.ForeignKey(GruppoM365, on_delete=models.CASCADE, related_name="membri")
    membro_id = models.CharField(max_length=64)
    tipo_membro = models.CharField(max_length=20, default="user")  # user | group | contact | device | altro
    nome = models.CharField(max_length=255, blank=True, default="")
    email = models.CharField(max_length=255, blank=True, default="")
    esterno = models.BooleanField(default=False)
    utente = models.ForeignKey(UtenteM365, null=True, blank=True, on_delete=models.SET_NULL, related_name="appartenenze")
    visto_dal = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["nome"]
        constraints = [models.UniqueConstraint(fields=["gruppo", "membro_id"], name="uniq_membro_gruppo_m365")]

    def __str__(self):
        return f"{self.nome} in {self.gruppo}"


class ModificaGruppoM365(models.Model):
    """Membro entrato o uscito da un gruppo, visto confrontando due letture consecutive."""

    AGGIUNTO = "aggiunto"
    RIMOSSO = "rimosso"
    AZIONI = [(AGGIUNTO, "Entrato"), (RIMOSSO, "Uscito")]

    gruppo = models.ForeignKey(GruppoM365, on_delete=models.CASCADE, related_name="modifiche")
    azione = models.CharField(max_length=10, choices=AZIONI)
    membro_id = models.CharField(max_length=64, db_index=True)
    nome = models.CharField(max_length=255, blank=True, default="")
    email = models.CharField(max_length=255, blank=True, default="")
    quando = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-quando"]

    def __str__(self):
        return f"{self.nome} {self.get_azione_display().lower()} {self.gruppo}"


class SoggettoTicket(models.Model):
    """A chi o a cosa si riferisce un ticket aperto a mano: un PC (nome host) o un account (UPN).

    Il collegamento nasce quando il ticket si apre dalla scheda PC, dalle pagine dei dispositivi
    o da SOC › Persone: le schede trovano i loro ticket da qui, non cercando il nome nel testo.
    """

    PC = "pc"
    ACCOUNT = "account"
    TIPI = [(PC, "PC"), (ACCOUNT, "Account")]

    ticket = models.ForeignKey(SecurityRemediationTicket, on_delete=models.CASCADE, related_name="soggetti")
    tipo = models.CharField(max_length=10, choices=TIPI)
    chiave = models.CharField(max_length=255)  # PC: nome breve minuscolo; account: UPN minuscolo

    class Meta:
        constraints = [models.UniqueConstraint(fields=["ticket", "tipo", "chiave"], name="uniq_soggetto_ticket")]
        indexes = [models.Index(fields=["tipo", "chiave"], name="sec_sogg_ticket_chiave")]

    def __str__(self):
        return f"{self.get_tipo_display()} {self.chiave}"


class AccessoM365(models.Model):
    """Un accesso a Microsoft 365 letto da ``auditLogs/signIns`` (passo «accessi» di Entra).

    Solo i dati per la scheda della persona: account, quando, app, Paese, IP, esito. Si tengono
    ``GIORNI_TENUTI`` giorni, poi la lettura successiva li cancella.
    """

    GIORNI_TENUTI = 30

    graph_id = models.CharField(max_length=64, unique=True)
    upn = models.CharField(max_length=255)
    quando = models.DateTimeField(db_index=True)
    app = models.CharField(max_length=120, blank=True, default="")
    client = models.CharField(max_length=80, blank=True, default="")
    ip = models.CharField(max_length=64, blank=True, default="")
    paese = models.CharField(max_length=8, blank=True, default="")
    citta = models.CharField(max_length=120, blank=True, default="")
    riuscito = models.BooleanField(default=True)
    errore = models.CharField(max_length=200, blank=True, default="")

    class Meta:
        ordering = ["-quando"]
        indexes = [models.Index(fields=["upn", "quando"], name="sec_acc_m365_upn_quando")]
        verbose_name = "Accesso a Microsoft 365"
        verbose_name_plural = "Accessi a Microsoft 365"

    def __str__(self):
        return f"{self.upn} {self.quando:%Y-%m-%d %H:%M}"


class PubblicazioneMod177(models.Model):
    """Ogni controllo del MOD.177 «E-mail gruppi e liste distribuzione»: pubblicato su SharePoint,
    invariato (stessa impronta dell'ultima pubblicazione) o non riuscito."""

    PUBBLICATO = "pubblicato"
    INVARIATO = "invariato"
    ERRORE = "errore"
    ESITI = [(PUBBLICATO, "Pubblicato"), (INVARIATO, "Nessuna modifica"), (ERRORE, "Non riuscito")]

    quando = models.DateTimeField(default=timezone.now, db_index=True)
    esito = models.CharField(max_length=12, choices=ESITI)
    rev = models.PositiveIntegerField(default=1)
    impronta = models.CharField(max_length=64, blank=True, default="")
    indirizzi = models.PositiveIntegerField(default=0)
    nome_file = models.CharField(max_length=255, blank=True, default="")
    web_url = models.URLField(max_length=1000, blank=True, default="")
    messaggio = models.TextField(blank=True, default="")
    manuale = models.BooleanField(default=False)
    utente = models.CharField(max_length=150, blank=True, default="")

    class Meta:
        ordering = ["-quando"]
        verbose_name = "Pubblicazione MOD.177"
        verbose_name_plural = "Pubblicazioni MOD.177"

    def __str__(self):
        return f"MOD.177 Rev.{self.rev} {self.get_esito_display().lower()} {self.quando:%d/%m/%Y %H:%M}"


# --- Registro identità: di chi è ogni account (persona, fornitore, servizio) ---------------------

class IdentitaAccount(models.Model):
    """Un account visto dai sistemi (AD, Microsoft 365, VPN, portale, badge) e il suo titolare.

    È la tabella unica «di chi è questo account»: la riempie la lettura ``identita``
    (``services.identita``) con le proposte automatiche; chi gestisce il SOC conferma o cambia
    il titolare dalla pagina SOC › Persone › Account da abbinare. Le righe confermate a mano
    (``manuale``) non vengono più toccate dalla lettura, che aggiorna solo presenza e ultimo accesso.
    La persona è l'id dell'anagrafica legacy (``anagrafica_dipendenti.id``): tabella non gestita,
    quindi un intero e non una FK, come nel resto del portale.
    """

    TIPO_AD = "ad"
    TIPO_M365 = "m365"
    TIPO_VPN = "vpn"
    TIPO_PORTALE = "portale"
    TIPO_BADGE = "badge"
    TIPI = [
        (TIPO_AD, "Active Directory"),
        (TIPO_M365, "Microsoft 365"),
        (TIPO_VPN, "VPN"),
        (TIPO_PORTALE, "Portale HUB"),
        (TIPO_BADGE, "Badge presenze"),
    ]

    TITOLARE_PERSONA = "persona"
    TITOLARE_FORNITORE = "fornitore"
    TITOLARE_SERVIZIO = "servizio"
    TITOLARE_NESSUNO = ""
    TITOLARI = [
        (TITOLARE_PERSONA, "Dipendente"),
        (TITOLARE_FORNITORE, "Fornitore"),
        (TITOLARE_SERVIZIO, "Servizio o casella condivisa"),
        (TITOLARE_NESSUNO, "Nessuno"),
    ]

    STATO_ABBINATO = "abbinato"
    STATO_CONFERMATO = "confermato"
    STATO_PROPOSTO = "proposto"
    STATO_CONFLITTO = "conflitto"
    STATO_SENZA = "senza_titolare"
    STATI = [
        (STATO_ABBINATO, "Abbinato in automatico"),
        (STATO_CONFERMATO, "Confermato a mano"),
        (STATO_PROPOSTO, "Proposta da confermare"),
        (STATO_CONFLITTO, "Più titolari possibili"),
        (STATO_SENZA, "Senza titolare"),
    ]

    tipo = models.CharField(max_length=10, choices=TIPI)
    chiave = models.CharField(max_length=255, help_text="Nome dell'account confrontabile: minuscole, senza dominio NetBIOS.")
    nome = models.CharField(max_length=255, blank=True, default="", help_text="Come lo mostra il sistema di origine.")
    titolare = models.CharField(max_length=10, choices=TITOLARI, blank=True, default="")
    anagrafica_id = models.IntegerField(null=True, blank=True, db_index=True)
    anagrafica_nome = models.CharField(max_length=255, blank=True, default="")
    fornitore = models.ForeignKey("anagrafica.Fornitore", null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="account_it")
    tecnico = models.ForeignKey("fornitori.TecnicoFornitore", null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="account_it")
    stato = models.CharField(max_length=16, choices=STATI, default=STATO_SENZA, db_index=True)
    motivo = models.CharField(max_length=255, blank=True, default="")
    candidati = models.JSONField(default=list, blank=True, help_text="[{\"anagrafica_id\", \"nome\"}] quando i titolari possibili sono più di uno.")
    manuale = models.BooleanField(default=False)
    confermato_da = models.CharField(max_length=150, blank=True, default="")
    confermato_il = models.DateTimeField(null=True, blank=True)
    abilitato = models.BooleanField(null=True, blank=True)
    ultimo_accesso = models.DateTimeField(null=True, blank=True)
    presente = models.BooleanField(default=True, db_index=True)
    visto_il = models.DateTimeField(null=True, blank=True)
    nota = models.CharField(max_length=500, blank=True, default="")
    aggiornato_il = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["tipo", "chiave"]
        verbose_name = "Account e titolare"
        verbose_name_plural = "Registro identità"
        constraints = [models.UniqueConstraint(fields=["tipo", "chiave"], name="sec_identita_tipo_chiave_unica")]
        indexes = [models.Index(fields=["titolare", "stato"], name="sec_identita_titolare_idx")]

    def __str__(self):
        return f"{self.get_tipo_display()} {self.nome or self.chiave}"

    @property
    def titolare_testo(self) -> str:
        if self.titolare == self.TITOLARE_PERSONA:
            return self.anagrafica_nome or f"anagrafica {self.anagrafica_id}"
        if self.titolare == self.TITOLARE_FORNITORE:
            nome = str(self.fornitore) if self.fornitore_id else "fornitore"
            return f"{self.tecnico.nome} ({nome})" if self.tecnico_id else nome
        if self.titolare == self.TITOLARE_SERVIZIO:
            return "Servizio o casella condivisa"
        return ""


class SostituzionePc(models.Model):
    """Un PC che sembra sostituito: stesso nome (e spesso stesso IP), macchina diversa.

    Il portale riconosce i PC dal nome, quindi il PC nuovo eredita la scheda, lo storico e l'asset del vecchio.
    La lettura «sostituzioni_pc» (``services.sostituzione_pc``) confronta seriale e MAC delle fonti con l'asset
    collegato e scrive qui la proposta con le prove; la conferma a mano ricollega asset, Intune, rete, software e
    CVE e archiva lo storico del vecchio. «Non è sostituito» la scarta per quel seriale o MAC.
    """

    PROPOSTA = "proposta"
    CONFERMATA = "confermata"
    SCARTATA = "scartata"
    STATI = [(PROPOSTA, "Da decidere"), (CONFERMATA, "Sostituzione confermata"), (SCARTATA, "Non è sostituito")]

    host = models.CharField(max_length=255, db_index=True, help_text="Nome normalizzato del PC (minuscolo, senza dominio).")
    host_display = models.CharField(max_length=255, blank=True, default="")
    asset_vecchio = models.ForeignKey("assets.Asset", on_delete=models.SET_NULL, null=True, blank=True, related_name="sostituzioni_pc")
    asset_nuovo = models.ForeignKey("assets.Asset", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    seriale_vecchio = models.CharField(max_length=120, blank=True, default="")
    seriale_nuovo = models.CharField(max_length=120, blank=True, default="")
    mac_nuovi = models.CharField(max_length=400, blank=True, default="", help_text="MAC del PC nuovo separati da spazio.")
    nome_vecchio_ora = models.CharField(max_length=255, blank=True, default="", help_text="Come si chiama adesso il PC vecchio, se una fonte lo vede.")
    impronta = models.CharField(max_length=64, db_index=True, help_text="Nome + asset + seriale o MAC nuovi: una proposta scartata non torna.")
    prove = models.JSONField(default=list, blank=True)
    stato = models.CharField(max_length=12, choices=STATI, default=PROPOSTA, db_index=True)
    rilevata_il = models.DateTimeField(default=timezone.now)
    vista_il = models.DateTimeField(default=timezone.now)
    sostituito_il = models.DateField(null=True, blank=True, help_text="Da quando c'è il PC nuovo: lo storico prima di questa data è del vecchio.")
    deciso_da = models.CharField(max_length=150, blank=True, default="")
    deciso_il = models.DateTimeField(null=True, blank=True)
    esito = models.JSONField(default=dict, blank=True, help_text="Cosa ha cambiato la conferma.")

    TIPO_PC_NUOVO = "pc_nuovo"
    TIPO_DISCO_SPOSTATO = "disco_spostato"
    TIPO_RIASSEGNATO = "riassegnato"
    TIPI = [
        (TIPO_PC_NUOVO, "PC nuovo installato da zero"),
        (TIPO_DISCO_SPOSTATO, "Disco del PC vecchio spostato nel PC nuovo (stessa installazione)"),
        (TIPO_RIASSEGNATO, "PC usato prima da un'altra persona"),
    ]
    tipo = models.CharField(max_length=20, choices=TIPI, blank=True, default="",
                            help_text="Come è avvenuta la sostituzione: decide CVE, programmi e reinizializzazione.")
    reinizializzato_il = models.DateField(null=True, blank=True,
                                          help_text="PC usato prima da un altro: quando è stato reinstallato (IDOR CN 02 §4.3).")
    reinizializzazione_registrata_da = models.CharField(max_length=150, blank=True, default="")

    class Meta:
        ordering = ["-rilevata_il"]
        verbose_name = "Sostituzione di un PC"
        verbose_name_plural = "Sostituzioni di PC"
        constraints = [models.UniqueConstraint(fields=["impronta"], name="sec_sostituzione_impronta_unica")]

    def __str__(self):
        return f"{self.host_display or self.host}: {self.get_stato_display()}"

    @property
    def da_reinizializzare(self) -> bool:
        return self.stato == self.CONFERMATA and self.tipo == self.TIPO_RIASSEGNATO and self.reinizializzato_il is None


class DestinoPc(models.Model):
    """Destino di un PC (o di un suo disco) che esce dall'uso: dismissione con prova (IDOR CN 02 «Dismissione e
    acquisizione nuovo Hardware» §4).

    Nasce dalla conferma di una sostituzione o a mano dalla pagina Ciclo di vita. Resta aperto finché i dati non
    sono cancellati (o il supporto distrutto), il PC non è riassegnato previa reinizializzazione o smaltito RAEE, e
    la checklist tecnica (Intune/Entra, account AD, licenza EPDR) non è chiusa.
    """

    IN_ATTESA = "in_attesa"
    RIUSO = "riuso"
    CANCELLATO = "cancellato"
    SMALTITO = "smaltito"
    STATI = [
        (IN_ATTESA, "In CED in attesa di cancellazione dei dati"),
        (RIUSO, "Da riassegnare previa reinizializzazione"),
        (CANCELLATO, "Dati cancellati o supporto distrutto"),
        (SMALTITO, "Smaltito RAEE"),
    ]
    METODO_SOVRASCRITTURA = "sovrascrittura"
    METODO_CRITTOGRAFICO = "crittografico"
    METODO_DISTRUZIONE = "distruzione"
    METODO_REINSTALLAZIONE = "reinstallazione"
    METODI = [
        (METODO_SOVRASCRITTURA, "Sovrascrittura software del disco"),
        (METODO_CRITTOGRAFICO, "Cancellazione crittografica (disco cifrato BitLocker / secure erase)"),
        (METODO_DISTRUZIONE, "Distruzione fisica del supporto"),
        (METODO_REINSTALLAZIONE, "Reinstallazione completa con formattazione (solo riuso interno)"),
    ]
    CHECKLIST = [
        ("intune", "Ritirato da Intune"),
        ("entra", "Dispositivo di Entra ID disabilitato o rimosso"),
        ("ad", "Account computer di Active Directory disabilitato o rimosso"),
        ("epdr", "Licenza WatchGuard EPDR liberata"),
    ]

    asset = models.ForeignKey("assets.Asset", on_delete=models.SET_NULL, null=True, blank=True, related_name="destini_pc")
    descrizione = models.CharField(max_length=255, help_text="Cosa esce dall'uso: il PC o il solo disco.")
    solo_disco = models.BooleanField(default=False)
    sostituzione = models.ForeignKey(SostituzionePc, on_delete=models.SET_NULL, null=True, blank=True, related_name="destini")
    stato = models.CharField(max_length=12, choices=STATI, default=IN_ATTESA, db_index=True)
    metodo = models.CharField(max_length=16, choices=METODI, blank=True, default="")
    cancellato_il = models.DateField(null=True, blank=True)
    cancellato_da = models.CharField(max_length=150, blank=True, default="")
    raee_formulario = models.CharField(max_length=80, blank=True, default="", help_text="Numero del formulario di identificazione rifiuti.")
    smaltito_il = models.DateField(null=True, blank=True)
    smaltito_da = models.CharField(max_length=150, blank=True, default="")
    fornitore = models.ForeignKey("anagrafica.Fornitore", on_delete=models.SET_NULL, null=True, blank=True, related_name="dismissioni_pc",
                                  help_text="Ditta che ha cancellato i dati o smaltito il PC (con contratto valido); vuoto = fatto all'interno.")
    approvato_da = models.CharField(max_length=150, blank=True, default="",
                                    help_text="Seconda persona che ha verificato cancellazione e destino (quattro occhi, ISO 27001 A.5.3).")
    approvato_il = models.DateTimeField(null=True, blank=True)
    checklist = models.JSONField(default=dict, blank=True, help_text='{voce: {"fatto": bool, "il": data, "da": utente, "auto": bool}}')
    note = models.TextField(blank=True, default="")
    creato_il = models.DateTimeField(default=timezone.now)
    creato_da = models.CharField(max_length=150, blank=True, default="")
    chiuso_il = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ["chiuso_il", "-creato_il"]
        verbose_name = "Destino di un PC dismesso"
        verbose_name_plural = "Destini dei PC dismessi"

    def __str__(self):
        return f"{self.descrizione}: {self.get_stato_display()}"


class ComputerAD(models.Model):
    """Account computer di Active Directory (fotografia della lettura ``registro_ad``): abilitato, ultimo accesso."""

    nome = models.CharField(max_length=120, unique=True, help_text="Nome normalizzato (minuscolo).")
    nome_display = models.CharField(max_length=120, blank=True, default="")
    dn = models.CharField(max_length=500, blank=True, default="")
    abilitato = models.BooleanField(default=True)
    sistema = models.CharField(max_length=120, blank=True, default="")
    ultimo_accesso = models.DateTimeField(null=True, blank=True)
    creato_ad_il = models.DateTimeField(null=True, blank=True)
    visto_il = models.DateTimeField(default=timezone.now)
    sparito_il = models.DateTimeField(null=True, blank=True)
    object_guid = models.CharField(max_length=64, blank=True, default="", db_index=True,
                                   help_text="objectGUID di AD: resta lo stesso quando il computer viene rinominato.")
    nome_precedente = models.CharField(max_length=120, blank=True, default="")
    rinominato_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "Account computer AD"
        verbose_name_plural = "Account computer AD"

    def __str__(self):
        return self.nome_display or self.nome


class PcFuoriRete(models.Model):
    """Asset «in uso» che nessuna fonte vede per scelta (macchine OT, chioschi isolati: MT CN 2716)."""

    asset = models.OneToOneField("assets.Asset", on_delete=models.CASCADE, related_name="fuori_rete")
    motivo = models.CharField(max_length=255)
    segnato_da = models.CharField(max_length=150, blank=True, default="")
    segnato_il = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = "Asset fuori rete per scelta"
        verbose_name_plural = "Asset fuori rete per scelta"


class ImprontaPc(models.Model):
    """Impronta hardware di un asset vista la prima volta che una fonte lo collega (MAC, modello, seriale).

    Serve a riconoscere le sostituzioni anche quando l'asset non ha MAC scritti: i MAC di WatchGuard collegati
    all'asset cambiano insieme alla macchina, quindi si confronta con la fotografia, non con il collegamento di oggi.
    """

    asset = models.OneToOneField("assets.Asset", on_delete=models.CASCADE, related_name="impronta_pc")
    host = models.CharField(max_length=255, blank=True, default="")
    macs = models.JSONField(default=list, blank=True)
    modello = models.CharField(max_length=120, blank=True, default="")
    seriale = models.CharField(max_length=120, blank=True, default="")
    entra_device_id = models.CharField(max_length=64, blank=True, default="",
                                       help_text="ID Entra dell'installazione di Windows di allora (azureADDeviceId).")
    rilevata_il = models.DateTimeField(default=timezone.now)
    origine = models.CharField(max_length=40, blank=True, default="", help_text="prima lettura | conferma sostituzione")

    class Meta:
        verbose_name = "Impronta hardware di un PC"
        verbose_name_plural = "Impronte hardware dei PC"


class NomePc(models.Model):
    """Storico dei nomi di ogni dispositivo, per fonte: un nome per (fonte, ID della fonte), con prima e ultima lettura.

    Scritto dopo ogni lettura di Intune, WatchGuard e AD (``identita_pc.registra_nomi``) con seriale e MAC visti in
    quel momento: serve a riconoscere una rinomina dall'hardware anche quando la fonte ha già sovrascritto il nome.
    """

    fonte = models.CharField(max_length=30)
    id_fonte = models.CharField(max_length=120, help_text="intune_id, device_id di WatchGuard, objectGUID (o nome) di AD.")
    nome = models.CharField(max_length=255, db_index=True, help_text="Nome normalizzato (minuscolo, senza dominio).")
    nome_display = models.CharField(max_length=255, blank=True, default="")
    seriale = models.CharField(max_length=120, blank=True, default="")
    macs = models.JSONField(default=list, blank=True)
    entra_device_id = models.CharField(max_length=64, blank=True, default="")
    primo_visto = models.DateTimeField(default=timezone.now)
    ultimo_visto = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["fonte", "id_fonte", "nome"], name="sec_nomepc_fonte_id_nome")]
        verbose_name = "Nome di un PC (storico)"
        verbose_name_plural = "Nomi dei PC (storico)"

    def __str__(self):
        return f"{self.nome_display or self.nome} ({self.fonte})"


class RinominaPc(models.Model):
    """Rinomina riconosciuta dall'hardware: un nome sparito da tutte le fonti e la stessa macchina sotto un altro nome.

    Prova forte (stesso seriale o stesso ID Entra) → ``automatica``: vale subito come le rinomine delle fonti.
    Solo MAC in comune (può essere una docking o un adattatore) → ``da_verificare``: si conferma dalla scheda del PC.
    """

    AUTOMATICA = "automatica"
    DA_VERIFICARE = "da_verificare"
    CONFERMATA = "confermata"
    SCARTATA = "scartata"
    STATI = [(AUTOMATICA, "Riconosciuta (stesso seriale)"), (DA_VERIFICARE, "Da verificare"),
             (CONFERMATA, "Confermata"), (SCARTATA, "È un altro PC")]
    VALIDE = (AUTOMATICA, CONFERMATA)

    vecchio = models.CharField(max_length=255, db_index=True)
    vecchio_display = models.CharField(max_length=255, blank=True, default="")
    nuovo = models.CharField(max_length=255, db_index=True)
    nuovo_display = models.CharField(max_length=255, blank=True, default="")
    prova = models.CharField(max_length=10, default="indizio", help_text="forte | indizio")
    motivo = models.CharField(max_length=300, blank=True, default="")
    dettaglio = models.JSONField(default=dict, blank=True)
    stato = models.CharField(max_length=20, choices=STATI, default=DA_VERIFICARE, db_index=True)
    rilevata_il = models.DateTimeField(default=timezone.now)
    deciso_da = models.CharField(max_length=150, blank=True, default="")
    deciso_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-rilevata_il"]
        constraints = [models.UniqueConstraint(fields=["vecchio", "nuovo"], name="sec_rinominapc_vecchio_nuovo")]
        verbose_name = "Rinomina di un PC (dall'hardware)"
        verbose_name_plural = "Rinomine dei PC (dall'hardware)"

    def __str__(self):
        return f"{self.vecchio_display or self.vecchio} → {self.nuovo_display or self.nuovo}"


class DispositivoEntra(models.Model):
    """Dispositivo registrato in Microsoft Entra ID (Graph ``/devices``, permesso ``Device.Read.All``).

    Fotografia della lettura «Dispositivi e chiavi BitLocker di Entra»: abilitato, ultimo accesso, tipo di join.
    Serve alla checklist delle dismissioni (voce «Entra») e alla lista dei dispositivi vecchi da disabilitare.
    """

    device_id = models.CharField(max_length=64, unique=True, help_text="deviceId: lo stesso di azureADDeviceId in Intune.")
    nome = models.CharField(max_length=200, blank=True, default="")
    abilitato = models.BooleanField(default=True)
    ultimo_accesso = models.DateTimeField(null=True, blank=True)
    tipo_join = models.CharField(max_length=30, blank=True, default="", help_text="AzureAd | ServerAd (ibrido) | Workplace")
    sistema = models.CharField(max_length=60, blank=True, default="")
    versione_sistema = models.CharField(max_length=60, blank=True, default="")
    registrato_il = models.DateTimeField(null=True, blank=True)
    visto_il = models.DateTimeField(default=timezone.now)
    sparito_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "Dispositivo Entra ID"
        verbose_name_plural = "Dispositivi Entra ID"

    def __str__(self):
        return self.nome or self.device_id


class ChiaveBitLocker(models.Model):
    """Chiave di ripristino BitLocker salvata in Entra ID: solo l'elenco (id, dispositivo, volume, data).

    Il contenuto della chiave non si legge né si salva mai (permesso ``BitlockerKey.ReadBasic.All``).
    """

    chiave_id = models.CharField(max_length=64, unique=True)
    device_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    volume = models.CharField(max_length=40, blank=True, default="", help_text="operatingSystemVolume | fixedDataVolume | removableDataVolume")
    creata_il = models.DateTimeField(null=True, blank=True)
    visto_il = models.DateTimeField(default=timezone.now)
    sparita_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Chiave BitLocker in Entra (solo elenco)"
        verbose_name_plural = "Chiavi BitLocker in Entra (solo elenco)"

    VOLUME_SISTEMA = "operatingSystemVolume"


def _percorso_allegato_destino(instance, filename):
    return f"security/dismissioni/{timezone.localdate():%Y}/{filename}"


class AllegatoDestino(models.Model):
    """Prova allegata a una dismissione (certificato di cancellazione, formulario RAEE…) con la sua impronta SHA-256:
    il file conservato si può confrontare con quello caricato (IDOR CN 02 §4, ISO 27001 A.7.14)."""

    CERTIFICATO = "certificato"
    FORMULARIO = "formulario"
    VERBALE = "verbale"
    FOTO = "foto"
    ALTRO = "altro"
    TIPI = [
        (CERTIFICATO, "Certificato di cancellazione dei dati"),
        (FORMULARIO, "Formulario RAEE"),
        (VERBALE, "Verbale di distruzione o di consegna"),
        (FOTO, "Foto del supporto distrutto"),
        (ALTRO, "Altro"),
    ]

    destino = models.ForeignKey(DestinoPc, on_delete=models.CASCADE, related_name="allegati")
    tipo = models.CharField(max_length=12, choices=TIPI, default=CERTIFICATO)
    file = models.FileField(upload_to=_percorso_allegato_destino, max_length=500,
                            storage=PrivateAttachmentStorage(download_hint="Scarica da SOC › Dispositivi › Ciclo di vita."))
    nome_originale = models.CharField(max_length=255)
    sha256 = models.CharField(max_length=64)
    dimensione = models.PositiveIntegerField(default=0)
    caricato_il = models.DateTimeField(default=timezone.now)
    caricato_da = models.CharField(max_length=150, blank=True, default="")

    class Meta:
        ordering = ["caricato_il"]
        verbose_name = "Allegato di una dismissione"
        verbose_name_plural = "Allegati delle dismissioni"

    def __str__(self):
        return f"{self.get_tipo_display()}: {self.nome_originale}"


class CredenzialeLaps(models.Model):
    """Password dell'amministratore locale salvata da Windows LAPS in Entra: solo l'elenco (dispositivo, ultimo
    salvataggio), mai la password (permesso ``DeviceLocalCredential.ReadBasic.All``)."""

    device_id = models.CharField(max_length=64, unique=True)
    nome = models.CharField(max_length=200, blank=True, default="")
    ultimo_backup = models.DateTimeField(null=True, blank=True)
    visto_il = models.DateTimeField(default=timezone.now)
    sparita_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Password LAPS in Entra (solo elenco)"
        verbose_name_plural = "Password LAPS in Entra (solo elenco)"


class RestituzionePc(models.Model):
    """Riconsegna di un dispositivo da parte di chi lascia l'azienda o cambia ruolo (ISO 27001 A.5.11), con il verbale."""

    POI_MAGAZZINO = "magazzino"
    POI_RIUSO = "riuso"
    POI_CANCELLAZIONE = "in_attesa"
    POI = [
        (POI_MAGAZZINO, "In magazzino"),
        (POI_RIUSO, "Da riassegnare previa reinizializzazione"),
        (POI_CANCELLAZIONE, "Dismissione: in CED in attesa di cancellazione dei dati"),
    ]

    asset = models.ForeignKey("assets.Asset", on_delete=models.SET_NULL, null=True, blank=True, related_name="restituzioni_pc")
    descrizione = models.CharField(max_length=255)
    persona_id = models.IntegerField(null=True, blank=True, help_text="AnagraficaDipendente di chi ha restituito.")
    persona = models.CharField(max_length=200)
    cessato_il = models.DateField(null=True, blank=True)
    restituito_il = models.DateField()
    ricevuto_da = models.CharField(max_length=150)
    condizioni = models.TextField(blank=True, default="", help_text="Stato del dispositivo e accessori riconsegnati.")
    poi = models.CharField(max_length=12, choices=POI, default=POI_MAGAZZINO)
    destino = models.ForeignKey(DestinoPc, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    registrato_da = models.CharField(max_length=150, blank=True, default="")
    registrato_il = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-restituito_il", "-id"]
        verbose_name = "Restituzione di un dispositivo"
        verbose_name_plural = "Restituzioni dei dispositivi"

    def __str__(self):
        return f"{self.descrizione}: {self.persona} il {self.restituito_il:%d/%m/%Y}"


class PcPerso(models.Model):
    """Dispositivo smarrito o rubato (ISO 27001 A.8.1, A.5.24-26): incidente collegato e checklist di contenimento
    (Entra e AD disabilitati, cancellazione remota da Intune, chiave BitLocker al sicuro)."""

    SMARRITO = "smarrito"
    RUBATO = "rubato"
    TIPI = [(SMARRITO, "Smarrito"), (RUBATO, "Rubato")]
    CHECKLIST = [
        ("entra", "Dispositivo di Entra ID disabilitato"),
        ("ad", "Account computer di Active Directory disabilitato"),
        ("intune", "Cancellazione remota (Wipe) o ritiro da Intune inviati"),
        ("password", "Password dell'utente cambiata e sessioni revocate"),
    ]

    asset = models.ForeignKey("assets.Asset", on_delete=models.SET_NULL, null=True, blank=True, related_name="perdite_pc")
    descrizione = models.CharField(max_length=255)
    tipo = models.CharField(max_length=10, choices=TIPI, default=SMARRITO)
    avvenuto_il = models.DateField()
    dove = models.CharField(max_length=255, blank=True, default="")
    note = models.TextField(blank=True, default="")
    cifrato = models.BooleanField(null=True, blank=True, help_text="Disco cifrato secondo Intune al momento della segnalazione.")
    chiave_in_entra = models.BooleanField(null=True, blank=True, help_text="Chiave BitLocker del disco di sistema in Entra al momento della segnalazione.")
    incidente = models.ForeignKey(SecurityIncident, on_delete=models.SET_NULL, null=True, blank=True, related_name="pc_persi")
    checklist = models.JSONField(default=dict, blank=True)
    segnalato_da = models.CharField(max_length=150, blank=True, default="")
    segnalato_il = models.DateTimeField(default=timezone.now)
    ritrovato_il = models.DateField(null=True, blank=True)
    chiuso_il = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ["chiuso_il", "-segnalato_il"]
        verbose_name = "Dispositivo smarrito o rubato"
        verbose_name_plural = "Dispositivi smarriti o rubati"

    def __str__(self):
        return f"{self.descrizione} ({self.get_tipo_display().lower()})"


class RiesameInventario(models.Model):
    """Riesame periodico dell'inventario dei dispositivi (ISO 27001 A.5.9): fotografia delle anomalie del Ciclo di vita,
    esito scritto da chi lo fa, impronta SHA-256 della fotografia."""

    eseguito_il = models.DateTimeField(default=timezone.now, db_index=True)
    eseguito_da = models.CharField(max_length=150)
    conteggi = models.JSONField(default=dict, blank=True)
    voci = models.JSONField(default=dict, blank=True, help_text="Per sezione, gli elementi visti (nomi) al momento del riesame.")
    esito = models.TextField(help_text="Cosa è stato verificato e le azioni decise.")
    sha256 = models.CharField(max_length=64)

    class Meta:
        ordering = ["-eseguito_il"]
        verbose_name = "Riesame dell'inventario dei dispositivi"
        verbose_name_plural = "Riesami dell'inventario dei dispositivi"

    def __str__(self):
        return f"Riesame inventario {timezone.localtime(self.eseguito_il):%d/%m/%Y} ({self.eseguito_da})"


def _percorso_verbale_firmato(instance, filename):
    return f"security/consegne/{timezone.localdate():%Y}/{filename}"


class ConsegnaPc(models.Model):
    """Consegna di un dispositivo a una persona con la presa visione del regolamento sull'uso degli strumenti
    informatici (ISO 27001 A.5.10 utilizzo accettabile, A.6.2 termini e condizioni d'impiego), con il verbale."""

    asset = models.ForeignKey("assets.Asset", on_delete=models.SET_NULL, null=True, blank=True, related_name="consegne_pc")
    descrizione = models.CharField(max_length=255)
    persona_id = models.IntegerField(null=True, blank=True, help_text="AnagraficaDipendente di chi riceve.")
    persona = models.CharField(max_length=200)
    consegnato_il = models.DateField()
    consegnato_da = models.CharField(max_length=150)
    regolamento = models.CharField(max_length=255, help_text="Documento letto e accettato (titolo e revisione).")
    accessori = models.TextField(blank=True, default="", help_text="Stato del dispositivo e accessori consegnati.")
    registrato_da = models.CharField(max_length=150, blank=True, default="")
    registrato_il = models.DateTimeField(default=timezone.now)
    firmato = models.FileField(upload_to=_percorso_verbale_firmato, max_length=500, blank=True, default="",
                               storage=PrivateAttachmentStorage(download_hint="Scarica da SOC › Dispositivi › Ciclo di vita."),
                               help_text="Scansione del verbale firmato da chi riceve e da chi consegna.")
    firmato_nome = models.CharField(max_length=255, blank=True, default="")
    firmato_sha256 = models.CharField(max_length=64, blank=True, default="")
    firmato_il = models.DateTimeField(null=True, blank=True)
    firmato_da = models.CharField(max_length=150, blank=True, default="", help_text="Chi ha caricato la scansione.")

    class Meta:
        ordering = ["-consegnato_il", "-id"]
        verbose_name = "Consegna di un dispositivo"
        verbose_name_plural = "Consegne dei dispositivi"

    def __str__(self):
        return f"{self.descrizione}: a {self.persona} il {self.consegnato_il:%d/%m/%Y}"


class ConfigurazioneIntunePc(models.Model):
    """Stato di un profilo di configurazione di Intune su un dispositivo (``deviceConfigurations/{id}/deviceStatuses``,
    permesso facoltativo ``DeviceManagementConfiguration.Read.All``): impostazioni di sicurezza applicate o in errore
    (ISO 27001 A.8.9). Graph non dà l'ID del dispositivo: si abbina per nome, come il resto del portale."""

    STATI_KO = ("error", "conflict", "nonCompliant")

    profilo_id = models.CharField(max_length=64)
    profilo_nome = models.CharField(max_length=255, blank=True, default="")
    dispositivo = models.CharField(max_length=200, db_index=True, help_text="Nome normalizzato (minuscolo, senza dominio).")
    dispositivo_display = models.CharField(max_length=200, blank=True, default="")
    utente_upn = models.CharField(max_length=255, blank=True, default="")
    stato = models.CharField(max_length=30, blank=True, default="", help_text="unknown, notApplicable, compliant, remediated, "
                                                                               "nonCompliant, error, conflict, notAssigned")
    segnalato_il = models.DateTimeField(null=True, blank=True)
    visto_il = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = [("profilo_id", "dispositivo")]
        verbose_name = "Profilo di configurazione Intune su un dispositivo"
        verbose_name_plural = "Profili di configurazione Intune sui dispositivi"

    def __str__(self):
        return f"{self.profilo_nome} su {self.dispositivo_display or self.dispositivo}: {self.stato}"

    @property
    def in_errore(self):
        return self.stato in self.STATI_KO
