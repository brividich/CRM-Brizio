from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone


class Issue(models.Model):
    class Category(models.TextChoices):
        BUG = "bug", "Bug"
        ACL = "acl", "ACL"
        UI = "ui", "UI"
        INTEGRATION = "integration", "Integration"
        AUTOMATION = "automation", "Automation"
        PERFORMANCE = "performance", "Performance"
        DATA = "data", "Data"
        SYSTEM = "system", "System"
        USER_REPORT = "user_report", "Segnalazione utente"

    class Severity(models.TextChoices):
        LOW = "low", "Bassa"
        MEDIUM = "medium", "Media"
        HIGH = "high", "Alta"
        CRITICAL = "critical", "Critica"

    class Source(models.TextChoices):
        WEB = "web", "Web"
        AUTOMATION = "automation", "Automation"
        USER_MANUAL = "user_manual", "Utente"
        SYSTEM_WATCHDOG = "system_watchdog", "Watchdog"

    class Status(models.TextChoices):
        NEW = "new", "Nuova"
        TRIAGE = "triage", "In triage"
        IN_PROGRESS = "in_progress", "In lavorazione"
        RESOLVED = "resolved", "Risolta"
        IGNORED = "ignored", "Ignorata"

    code = models.CharField(max_length=32, unique=True)
    title = models.CharField(max_length=255)
    category = models.CharField(max_length=24, choices=Category.choices, db_index=True)
    severity = models.CharField(max_length=16, choices=Severity.choices, db_index=True)
    source = models.CharField(max_length=24, choices=Source.choices, db_index=True)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.NEW, db_index=True)
    fingerprint = models.CharField(max_length=64, db_index=True)
    first_seen_at = models.DateTimeField(default=timezone.now)
    last_seen_at = models.DateTimeField(default=timezone.now, db_index=True)
    occurrences_count = models.PositiveIntegerField(default=1)
    affected_users_count = models.PositiveIntegerField(default=0)
    module_name = models.CharField(max_length=100, blank=True, default="")
    current_url = models.CharField(max_length=500, blank=True, default="")
    route_name = models.CharField(max_length=200, blank=True, default="")
    release_version = models.CharField(max_length=64, blank=True, default="")
    environment = models.CharField(max_length=64, blank=True, default="")
    is_regression = models.BooleanField(default=False)
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="monitoring_issues_assigned",
    )
    created_by_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="monitoring_issues_created",
    )
    notes_internal = models.TextField(blank=True, default="")
    resolution_summary = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-last_seen_at", "-id"]
        indexes = [
            models.Index(fields=["status"]),
            models.Index(fields=["severity"]),
            models.Index(fields=["last_seen_at"]),
            models.Index(fields=["fingerprint"]),
        ]

    def __str__(self) -> str:
        return f"{self.code} - {self.title}"


class IssueOccurrence(models.Model):
    issue = models.ForeignKey(Issue, on_delete=models.CASCADE, related_name="occurrences")
    occurred_at = models.DateTimeField(default=timezone.now, db_index=True)
    source = models.CharField(max_length=24, choices=Issue.Source.choices)
    category = models.CharField(max_length=24, choices=Issue.Category.choices)
    severity = models.CharField(max_length=16, choices=Issue.Severity.choices)
    status_code = models.PositiveIntegerField(null=True, blank=True)
    method = models.CharField(max_length=16, blank=True, default="")
    current_url = models.CharField(max_length=500, blank=True, default="")
    route_name = models.CharField(max_length=200, blank=True, default="")
    module_name = models.CharField(max_length=100, blank=True, default="")
    view_name = models.CharField(max_length=255, blank=True, default="")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="monitoring_issue_occurrences",
    )
    username_snapshot = models.CharField(max_length=255, blank=True, default="")
    legacy_user_id = models.IntegerField(null=True, blank=True)
    session_key = models.CharField(max_length=64, blank=True, default="")
    request_id = models.CharField(max_length=128, blank=True, default="")
    message = models.TextField(blank=True, default="")
    exception_class = models.CharField(max_length=255, blank=True, default="")
    traceback_text = models.TextField(blank=True, default="")
    user_agent = models.CharField(max_length=500, blank=True, default="")
    remote_addr = models.CharField(max_length=64, blank=True, default="")
    extra_json = models.JSONField(default=dict, blank=True)
    release_version = models.CharField(max_length=64, blank=True, default="")
    environment = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-occurred_at", "-id"]
        indexes = [
            models.Index(fields=["occurred_at"]),
            models.Index(fields=["issue", "-occurred_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.issue.code} @ {self.occurred_at:%Y-%m-%d %H:%M:%S}"


class UserProblemReport(models.Model):
    issue = models.ForeignKey(
        Issue,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="user_problem_reports",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="monitoring_problem_reports",
    )
    username_snapshot = models.CharField(max_length=255, blank=True, default="")
    current_url = models.CharField(max_length=500, blank=True, default="")
    route_name = models.CharField(max_length=200, blank=True, default="")
    module_name = models.CharField(max_length=100, blank=True, default="")
    message = models.TextField()
    browser_info = models.CharField(max_length=500, blank=True, default="")
    extra_json = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"Report #{self.pk} - {self.username_snapshot or 'anonimo'}"


class AutomationJob(models.Model):
    code = models.CharField(max_length=100, unique=True)
    name = models.CharField(max_length=255)
    module_name = models.CharField(max_length=100, blank=True, default="")
    description = models.TextField(blank=True, default="")
    schedule_hint = models.CharField(max_length=255, blank=True, default="")
    is_active = models.BooleanField(default=True, db_index=True)
    is_critical = models.BooleanField(default=False, db_index=True)
    expected_max_interval_minutes = models.PositiveIntegerField(null=True, blank=True)
    expected_max_duration_seconds = models.PositiveIntegerField(null=True, blank=True)
    alert_after_consecutive_failures = models.PositiveIntegerField(default=3)
    owners_text = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "code"]

    def __str__(self) -> str:
        return f"{self.name} [{self.code}]"


class AutomationExecution(models.Model):
    class Status(models.TextChoices):
        SUCCESS = "success", "Success"
        WARNING = "warning", "Warning"
        FAILED = "failed", "Failed"
        MISSED = "missed", "Missed"

    class TriggerType(models.TextChoices):
        SCHEDULER = "scheduler", "Scheduler"
        MANUAL = "manual", "Manual"
        RETRY = "retry", "Retry"
        WATCHDOG = "watchdog", "Watchdog"

    job = models.ForeignKey(AutomationJob, on_delete=models.CASCADE, related_name="executions")
    started_at = models.DateTimeField(default=timezone.now, db_index=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    duration_seconds = models.PositiveIntegerField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.WARNING, db_index=True)
    trigger_type = models.CharField(max_length=16, choices=TriggerType.choices, default=TriggerType.SCHEDULER)
    run_identifier = models.CharField(max_length=128, null=True, blank=True)
    message = models.TextField(blank=True, default="")
    exception_class = models.CharField(max_length=255, blank=True, default="")
    traceback_text = models.TextField(blank=True, default="")
    payload_json = models.JSONField(default=dict, blank=True)
    related_issue = models.ForeignKey(
        Issue,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="automation_executions",
    )
    retry_count = models.PositiveIntegerField(default=0)
    release_version = models.CharField(max_length=64, blank=True, default="")
    environment = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-started_at", "-id"]
        indexes = [
            models.Index(fields=["started_at"]),
            models.Index(fields=["status"]),
            models.Index(fields=["job", "-started_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.job.code} - {self.status} - {self.started_at:%Y-%m-%d %H:%M:%S}"


class ScheduleControl(models.Model):
    """Stato di abilitazione DUREVOLE di uno Schedule django-q, gestito dalla
    centrale di comando. ``setup_q_schedules`` lo consulta: se ``enabled=False``
    NON registra (ed elimina) lo schedule, anche dopo un redeploy. La cadenza
    resta definita nel codice (``automazioni/schedules.py`` = fonte di verità)."""

    name = models.CharField(max_length=120, unique=True, db_index=True)
    enabled = models.BooleanField(default=True)
    # Pausa a tempo (digest e promemoria): lo schedule resta registrato e attivo, ma
    # ``run_managed_flow`` salta i giri fino a questa data compresa, poi riparte da solo.
    sospeso_fino = models.DateField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="monitoring_schedule_controls",
    )

    class Meta:
        verbose_name = "controllo schedule"
        verbose_name_plural = "controlli schedule"

    def __str__(self) -> str:
        return f"{self.name} [{'on' if self.enabled else 'off'}]"


class BackupRun(models.Model):
    """Esito di un'esecuzione del motore di backup (``manage.py hub_backup``) e
    dei lavori collegati (verifica, retention, archivio audit). Il dettaglio
    completo sta nel ``manifest.json`` del set; qui un riassunto senza segreti
    e con percorsi relativi al target."""

    class Kind(models.TextChoices):
        FULL = "full", "Database completo"
        LOG = "log", "Log delle transazioni"
        FILES = "files", "File (media e radici private)"
        HOST = "host", "Fotografia della macchina"
        RETENTION = "retention", "Retention"
        VERIFY = "verify", "Verifica"
        AUDIT_ARCHIVE = "audit_archive", "Archivio audit"
        OFFSITE = "offsite", "Copia fuori sede"
        CHECKDB = "checkdb", "Controllo integrità"
        MAINTENANCE = "maintenance", "Manutenzione DB"

    class Status(models.TextChoices):
        RUNNING = "running", "In corso"
        OK = "ok", "OK"
        WARNING = "warning", "Con avvisi"
        FAILED = "failed", "Fallito"
        # Lavoro non eseguito perché non applicabile (es. LOG con recovery SIMPLE,
        # copia fuori sede non configurata): non è un successo né un errore.
        SKIPPED = "skipped", "Saltato"

    env = models.CharField(max_length=20, db_index=True)
    kind = models.CharField(max_length=20, choices=Kind.choices, db_index=True)
    database = models.CharField(max_length=128, blank=True, default="")
    started_at = models.DateTimeField(default=timezone.now, db_index=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.RUNNING, db_index=True)
    set_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    target = models.CharField(max_length=500, blank=True, default="")
    bytes = models.BigIntegerField(default=0)
    sha256 = models.CharField(max_length=64, blank=True, default="")
    verify_status = models.CharField(max_length=20, blank=True, default="")
    error = models.TextField(blank=True, default="")
    manifest = models.JSONField(default=dict, blank=True)
    host = models.CharField(max_length=128, blank=True, default="")

    class Meta:
        ordering = ["-started_at", "-id"]
        indexes = [models.Index(fields=["env", "kind", "-started_at"])]
        verbose_name = "esecuzione backup"
        verbose_name_plural = "esecuzioni backup"

    def __str__(self) -> str:
        return f"{self.env} {self.kind} {self.status} {self.started_at:%Y-%m-%d %H:%M}"


class RestoreDrill(models.Model):
    """Prova di ripristino automatica (``manage.py hub_restore_drill``)."""

    class Status(models.TextChoices):
        RUNNING = "running", "In corso"
        OK = "ok", "OK"
        WARNING = "warning", "Con avvisi"
        FAILED = "failed", "Fallito"

    env = models.CharField(max_length=20, db_index=True, default="")
    started_at = models.DateTimeField(default=timezone.now, db_index=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.RUNNING, db_index=True)
    full_set_id = models.CharField(max_length=64, blank=True, default="")
    last_log_set_id = models.CharField(max_length=64, blank=True, default="")
    point_in_time = models.DateTimeField(null=True, blank=True)
    rto_seconds = models.PositiveIntegerField(null=True, blank=True)
    checks = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-started_at", "-id"]
        verbose_name = "prova di ripristino"
        verbose_name_plural = "prove di ripristino"

    def __str__(self) -> str:
        return f"drill {self.status} {self.started_at:%Y-%m-%d %H:%M}"


class DbIntegrityCheck(models.Model):
    """Esito di un controllo di integrità del database (DBCC CHECKDB): sulla copia
    ripristinata dalla prova di ripristino (``source=drill``) o sul database vivo
    (``source=live``). È la prova che i backup contengono un database sano."""

    class Source(models.TextChoices):
        DRILL = "drill", "Copia della prova di ripristino"
        LIVE = "live", "Database vivo"

    class Mode(models.TextChoices):
        PHYSICAL = "physical", "Fisico (PHYSICAL_ONLY)"
        LOGICAL = "logical", "Logico completo"

    class Status(models.TextChoices):
        OK = "ok", "OK"
        FAILED = "failed", "Fallito"

    env = models.CharField(max_length=20)
    database = models.CharField(max_length=128)
    checked_at = models.DateTimeField(default=timezone.now, db_index=True)
    source = models.CharField(max_length=10, choices=Source.choices)
    mode = models.CharField(max_length=10, choices=Mode.choices)
    status = models.CharField(max_length=10, choices=Status.choices, db_index=True)
    duration_s = models.PositiveIntegerField(null=True, blank=True)
    full_set_id = models.CharField(max_length=64, blank=True, default="")
    error = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-checked_at", "-id"]
        indexes = [models.Index(fields=["env", "database", "-checked_at"], name="mon_dbcheck_env_db_recenti")]
        verbose_name = "controllo di integrità del database"
        verbose_name_plural = "controlli di integrità del database"

    def __str__(self) -> str:
        return f"{self.env} {self.database} {self.mode} {self.status} {self.checked_at:%Y-%m-%d %H:%M}"
