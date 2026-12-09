from django import forms
from django.core.exceptions import ValidationError

from .models import (
    SecurityMailboxSource,
    BackupExpectedJobConfig,
    BackupRestoreTest,
    SecurityAlertRuleConfig,
    SecurityAlertSuppressionRule,
    SecurityCenterSetting,
    SecurityIncident,
    SecurityNotificationChannel,
    SecurityParserConfig,
    SecuritySourceConfig,
    SecurityTicketConfig,
)


JSON_TEXTAREA = forms.Textarea(attrs={"rows": 3})

COMMON_LABELS = {
    "aggregation_strategy": "Strategia aggregazione",
    "alert_on_duration_anomaly": "Alert su anomalia durata",
    "alert_on_failure": "Alert su fallimento",
    "alert_on_missing": "Alert su mancante",
    "alert_on_size_anomaly": "Alert su anomalia dimensione",
    "auto_close_enabled": "Chiusura automatica attiva",
    "auto_create_evidence_container": "Crea contenitore evidenze automatico",
    "auto_create_ticket": "Crea ticket automatico",
    "channel_type": "Tipo canale",
    "code": "Codice",
    "conditions_json": "Condizioni JSON",
    "config_json": "Configurazione JSON",
    "cooldown_minutes": "Cooldown minuti",
    "critical_asset": "Asset critico",
    "dedup_window_minutes": "Finestra dedup minuti",
    "default_assignee": "Assegnatario predefinito",
    "default_group": "Gruppo predefinito",
    "description": "Descrizione",
    "device_name": "Nome dispositivo",
    "enabled": "Attivo",
    "event_type": "Tipo evento",
    "expected_days_of_week": "Giorni attesi",
    "expected_frequency": "Frequenza attesa",
    "expected_start_time_from": "Ora inizio da",
    "expected_start_time_to": "Ora inizio a",
    "expires_at": "Scadenza",
    "input_type": "Tipo input",
    "is_active": "Attiva",
    "is_secret": "Segreto",
    "job_name": "Nome job",
    "mailbox_sender_patterns": "Pattern mittente mailbox",
    "mailbox_subject_patterns": "Pattern oggetto mailbox",
    "match_payload": "Payload matching",
    "max_duration_minutes": "Durata massima minuti",
    "max_transferred_gb": "GB massimi trasferiti",
    "metadata_json": "Metadati JSON",
    "metric_name": "Nome metrica",
    "min_transferred_gb": "GB minimi trasferiti",
    "missing_after_hours": "Mancante dopo ore",
    "name": "Nome",
    "nas_name": "Nome NAS",
    "notify_on_new_alert": "Notifica nuovo alert",
    "notify_on_sla_breach": "Notifica violazione SLA",
    "notify_on_ticket_created": "Notifica ticket creato",
    "owner": "Responsabile",
    "parser_name": "Nome parser",
    "priority": "Priorita",
    "reason": "Motivo",
    "recipients": "Destinatari",
    "reopen_on_recurrence": "Riapri su ricorrenza",
    "replace_webhook_secret": "Sostituisci segreto webhook",
    "scope_type": "Tipo ambito",
    "severity": "Severita",
    "severity_mapping_json": "Mappatura severità (JSON)",
    "severity_min": "Severita minima",
    "sla_by_severity": "SLA per severita",
    "source": "Sorgente",
    "source_type": "Tipo sorgente",
    "starts_at": "Inizia il",
    "statuses": "Stati",
    "threshold_json": "Soglia JSON",
    "threshold_value": "Valore soglia",
    "value": "Valore",
    "vendor": "Fornitore",
}


class SecurityCenterSettingForm(forms.ModelForm):
    class Meta:
        model = SecurityCenterSetting
        fields = ["value", "description", "is_secret"]
        labels = COMMON_LABELS
        widgets = {"value": JSON_TEXTAREA}


FREQUENCY_LABELS_IT = {
    "manual": "Manuale",
    "hourly": "Oraria",
    "daily": "Giornaliera",
    "weekly": "Settimanale",
    "monthly": "Mensile",
}


class PatternListField(forms.CharField):
    """Lista di pattern come testo «uno per riga» (prima: JSON grezzo da scrivere a mano)."""

    widget = forms.Textarea(attrs={"rows": 3, "placeholder": "Uno per riga, es. *watchguard*"})

    def prepare_value(self, value):
        if isinstance(value, (list, tuple)):
            return "\n".join(str(item) for item in value)
        return value

    def to_python(self, value):
        if isinstance(value, (list, tuple)):
            return [str(item).strip() for item in value if str(item).strip()]
        text = super().to_python(value) or ""
        return [line.strip() for line in text.splitlines() if line.strip()]


class SecuritySourceConfigForm(forms.ModelForm):
    mailbox_sender_patterns = PatternListField(
        label="Pattern mittente", required=False,
        help_text="Uno per riga; * vale per qualsiasi testo (es. *@watchguard.com).",
    )
    mailbox_subject_patterns = PatternListField(
        label="Pattern oggetto", required=False,
        help_text="Uno per riga; basta che l'oggetto corrisponda a uno di essi.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["expected_frequency"].choices = [
            (value, FREQUENCY_LABELS_IT.get(value, label)) for value, label in self.fields["expected_frequency"].choices
        ]
        self.fields["expected_time_window_start"].label = "Finestra attesa: dalle"
        self.fields["expected_time_window_end"].label = "Finestra attesa: alle"

    class Meta:
        model = SecuritySourceConfig
        fields = [
            "name",
            "source_type",
            "vendor",
            "enabled",
            "description",
            "expected_frequency",
            "expected_time_window_start",
            "expected_time_window_end",
            "mailbox_sender_patterns",
            "mailbox_subject_patterns",
            "parser_name",
            "severity_mapping_json",
            "metadata_json",
        ]
        labels = COMMON_LABELS
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "mailbox_sender_patterns": JSON_TEXTAREA,
            "mailbox_subject_patterns": JSON_TEXTAREA,
            "severity_mapping_json": JSON_TEXTAREA,
            "metadata_json": JSON_TEXTAREA,
            "expected_time_window_start": forms.TimeInput(attrs={"type": "time"}),
            "expected_time_window_end": forms.TimeInput(attrs={"type": "time"}),
        }


class SecurityParserConfigForm(forms.ModelForm):
    class Meta:
        model = SecurityParserConfig
        fields = ["parser_name", "enabled", "priority", "source_type", "input_type", "description", "config_json"]
        labels = COMMON_LABELS
        widgets = {"description": forms.Textarea(attrs={"rows": 3}), "config_json": JSON_TEXTAREA}


class SecurityAlertRuleConfigForm(forms.ModelForm):
    class Meta:
        model = SecurityAlertRuleConfig
        fields = [
            "code",
            "name",
            "enabled",
            "source_type",
            "metric_name",
            "condition_operator",
            "threshold_value",
            "threshold_json",
            "severity",
            "cooldown_minutes",
            "dedup_window_minutes",
            "auto_create_ticket",
            "auto_create_evidence_container",
            "description",
        ]
        labels = COMMON_LABELS
        widgets = {"threshold_json": JSON_TEXTAREA, "description": forms.Textarea(attrs={"rows": 3})}


class SecurityAlertSuppressionRuleForm(forms.ModelForm):
    class Meta:
        model = SecurityAlertSuppressionRule
        fields = [
            "name",
            "is_active",
            "scope_type",
            "source",
            "event_type",
            "severity",
            "match_payload",
            "conditions_json",
            "starts_at",
            "expires_at",
            "reason",
            "owner",
        ]
        labels = COMMON_LABELS
        widgets = {
            "match_payload": JSON_TEXTAREA,
            "conditions_json": JSON_TEXTAREA,
            "starts_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "expires_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "reason": forms.Textarea(attrs={"rows": 3}),
        }

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("reason"):
            raise ValidationError("Le regole di soppressione richiedono un motivo.")
        if not cleaned.get("owner"):
            raise ValidationError("Le regole di soppressione richiedono un responsabile.")
        if cleaned.get("starts_at") and cleaned.get("expires_at") and cleaned["expires_at"] <= cleaned["starts_at"]:
            raise ValidationError("La scadenza deve essere successiva all'inizio.")
        return cleaned


class BackupExpectedJobConfigForm(forms.ModelForm):
    class Meta:
        model = BackupExpectedJobConfig
        fields = [
            "job_name",
            "device_name",
            "nas_name",
            "enabled",
            "critical_asset",
            "expected_days_of_week",
            "expected_start_time_from",
            "expected_start_time_to",
            "max_duration_minutes",
            "min_transferred_gb",
            "max_transferred_gb",
            "missing_after_hours",
            "alert_on_missing",
            "alert_on_failure",
            "alert_on_duration_anomaly",
            "alert_on_size_anomaly",
        ]
        labels = COMMON_LABELS
        widgets = {
            "expected_days_of_week": JSON_TEXTAREA,
            "expected_start_time_from": forms.TimeInput(attrs={"type": "time"}),
            "expected_start_time_to": forms.TimeInput(attrs={"type": "time"}),
        }


class SecurityNotificationChannelForm(forms.ModelForm):
    replace_webhook_secret = forms.CharField(label=COMMON_LABELS["replace_webhook_secret"], required=False, widget=forms.PasswordInput(render_value=False))

    class Meta:
        model = SecurityNotificationChannel
        fields = [
            "name",
            "channel_type",
            "enabled",
            "severity_min",
            "recipients",
            "notify_on_new_alert",
            "notify_on_ticket_created",
            "notify_on_sla_breach",
            "cooldown_minutes",
        ]
        labels = COMMON_LABELS
        widgets = {"recipients": forms.Textarea(attrs={"rows": 3})}


class SecurityTicketConfigForm(forms.ModelForm):
    class Meta:
        model = SecurityTicketConfig
        fields = [
            "aggregation_strategy",
            "default_assignee",
            "default_group",
            "statuses",
            "auto_close_enabled",
            "reopen_on_recurrence",
            "sla_by_severity",
        ]
        labels = COMMON_LABELS
        widgets = {"statuses": JSON_TEXTAREA, "sla_by_severity": JSON_TEXTAREA}


class SecurityMailboxSourceForm(forms.ModelForm):
    """Casella mail da leggere via Microsoft Graph (prima non creabile dall'HUB)."""

    SOURCE_TYPE_UI_CHOICES = [
        ("graph", "Microsoft 365 (Graph)"),
        ("manual", "Solo caricamento manuale (nessuna lettura)"),
    ]

    class Meta:
        model = SecurityMailboxSource
        fields = [
            "name",
            "enabled",
            "source_type",
            "mailbox_address",
            "description",
            "sender_allowlist_text",
            "require_verified_sender",
            "subject_include_text",
            "subject_exclude_text",
            "expected_every_hours",
            "max_messages_per_run",
            "process_attachments",
            "process_email_body",
        ]
        labels = {
            "name": "Nome",
            "enabled": "Attiva (lettura automatica)",
            "source_type": "Tipo",
            "mailbox_address": "Indirizzo della casella",
            "description": "Descrizione",
            "sender_allowlist_text": "Mittenti ammessi",
            "require_verified_sender": "Accetta solo mittenti verificati (DKIM/SPF)",
            "subject_include_text": "L'oggetto deve contenere",
            "subject_exclude_text": "Escludi se l'oggetto contiene",
            "expected_every_hours": "Report atteso almeno ogni (ore)",
            "max_messages_per_run": "Mail massime per lettura",
            "process_attachments": "Analizza gli allegati",
            "process_email_body": "Analizza il testo della mail",
        }
        help_texts = {
            "mailbox_address": "La casella che riceve i report (es. soc@azienda.it). L'app Entra del portale deve avere il permesso Mail.Read.",
            "sender_allowlist_text": "Uno per riga: indirizzo completo o dominio (es. microsoft.com). Vuoto = tutti.",
            "subject_include_text": "Uno per riga; vuoto = nessun filtro.",
            "subject_exclude_text": "Uno per riga.",
            "expected_every_hours": "0 = nessun controllo. Se non arriva nulla entro questo intervallo parte un alert «sorgente silenziosa».",
            "require_verified_sender": "Più sicuro, ma scarta le mail senza intestazione Authentication-Results.",
        }
        widgets = {
            "description": forms.Textarea(attrs={"rows": 2}),
            "sender_allowlist_text": forms.Textarea(attrs={"rows": 3, "placeholder": "microsoft.com, watchguard.com (uno per riga)"}),
            "subject_include_text": forms.Textarea(attrs={"rows": 2}),
            "subject_exclude_text": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["source_type"].choices = self.SOURCE_TYPE_UI_CHOICES
        if not self.instance.pk:
            self.initial.setdefault("source_type", "graph")
            self.initial.setdefault("expected_every_hours", 24)

    def clean(self):
        data = super().clean()
        if data.get("source_type") == "graph" and not data.get("mailbox_address") and "mailbox_address" in self.fields:
            self.add_error("mailbox_address", "Obbligatorio per leggere la casella con Microsoft Graph.")
        return data


class MailboxGeneralForm(SecurityMailboxSourceForm):
    """Sezione «Generale» della pagina casella."""

    class Meta(SecurityMailboxSourceForm.Meta):
        fields = ["name", "enabled", "source_type", "mailbox_address", "description", "expected_every_hours", "max_messages_per_run"]


class MailboxContentForm(forms.ModelForm):
    """Sezione «Allegati e testo»."""

    class Meta:
        model = SecurityMailboxSource
        fields = ["process_attachments", "process_email_body", "attachment_extensions"]
        labels = {
            "process_attachments": "Analizza gli allegati (gli ZIP vengono aperti)",
            "process_email_body": "Analizza il testo della mail",
            "attachment_extensions": "Solo questi tipi di allegato",
        }
        help_texts = {"attachment_extensions": "Separati da virgola, es. csv,pdf,zip. Vuoto = tutti."}


class MailboxFiltersForm(forms.Form):
    """Sezione «Quali mail importare»: filtri pronti per fornitore + parole libere."""

    presets = forms.MultipleChoiceField(label="Report di", required=False, widget=forms.CheckboxSelectMultiple)
    extra_subjects = forms.CharField(label="Altre parole che l'oggetto può contenere", required=False,
                                     widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Una per riga"}))
    subject_exclude_text = forms.CharField(label="Escludi se l'oggetto contiene", required=False,
                                           widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Una per riga, es. RE: oppure I:"}))
    sender_allowlist_text = forms.CharField(label="Solo da questi mittenti", required=False,
                                            help_text="Uno per riga: indirizzo completo o dominio. Vuoto = tutti. Attenzione: se i report ti arrivano inoltrati, il mittente è chi inoltra.",
                                            widget=forms.Textarea(attrs={"rows": 2, "placeholder": "watchguard.com"}))
    require_verified_sender = forms.BooleanField(label="Accetta solo mittenti verificati (DKIM/SPF)", required=False,
                                                 help_text="Più sicuro, ma scarta le mail inoltrate o senza intestazione Authentication-Results.")

    def __init__(self, *args, **kwargs):
        from security.services.mailbox_setup import SUBJECT_PRESETS

        super().__init__(*args, **kwargs)
        self.fields["presets"].choices = [(code, f"{label} — {', '.join(words)}") for code, label, words in SUBJECT_PRESETS]


def _datetime_widget():
    # Senza format il browser riceve «2026-10-06 10:00:00» e il campo resta vuoto in modifica.
    return forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")


class SecurityIncidentForm(forms.ModelForm):
    """Modulo del registro incidenti. Le date di notifica si registrano con i pulsanti
    dedicati (lasciano traccia con il riferimento), non da qui."""

    significance_criteria = forms.MultipleChoiceField(
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label="Criteri di significatività (art. 25 c. 3 D.Lgs. 138/2024)",
    )

    class Meta:
        model = SecurityIncident
        fields = [
            "title", "category", "severity", "status", "owner", "detected_at", "occurred_at", "resolved_at",
            "description", "is_significant", "significance_criteria", "suspected_malicious", "cross_border",
            "personal_data_breach", "affected_services", "affected_users_count", "impact_description",
            "root_cause", "actions_taken", "lessons_learned", "csirt_reference",
        ]
        widgets = {
            "detected_at": _datetime_widget(),
            "occurred_at": _datetime_widget(),
            "resolved_at": _datetime_widget(),
            "description": forms.Textarea(attrs={"rows": 3}),
            "affected_services": forms.Textarea(attrs={"rows": 2}),
            "impact_description": forms.Textarea(attrs={"rows": 3}),
            "root_cause": forms.Textarea(attrs={"rows": 3}),
            "actions_taken": forms.Textarea(attrs={"rows": 3}),
            "lessons_learned": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        from django.contrib.auth import get_user_model

        from security.services.incidents import FIELD_LABELS, SIGNIFICANCE_CRITERIA

        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if name in FIELD_LABELS and name != "significance_criteria":
                field.label = FIELD_LABELS[name]
        self.fields["significance_criteria"].choices = SIGNIFICANCE_CRITERIA
        # Le scelte del modello sono in inglese («Critical»): in pagina come nel resto del SOC.
        from security.services.periodic_report import SEVERITY_LABELS, SEVERITY_ORDER

        self.fields["severity"].choices = [(value, SEVERITY_LABELS[value]) for value in SEVERITY_ORDER]
        from core.form_fields import user_display_label

        from core.persone_tendine import imposta_tendina_persone, utenti_in_forza

        # In forza e COGNOME NOME; il responsabile già salvato resta scelto.
        imposta_tendina_persone(
            self.fields["owner"],
            utenti_in_forza(get_user_model().objects.all()),
            tieni=[getattr(self.instance, "owner_id", None)],
        )
        self.fields["owner"].label_from_instance = user_display_label
        self.fields["owner"].required = False
        for name in ("detected_at", "occurred_at", "resolved_at"):
            self.fields[name].input_formats = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"]
        self.fields["detected_at"].help_text = "Quando ve ne siete accorti: da qui partono le scadenze 24 h / 72 h."
        self.fields["is_significant"].help_text = "Se sì, scattano pre-notifica (24 h), notifica (72 h) e relazione finale (1 mese) al CSIRT Italia."
        self.fields["personal_data_breach"].help_text = "Se sì, scatta la notifica al Garante entro 72 h (GDPR art. 33)."

    def clean(self):
        cleaned = super().clean()
        detected, occurred, resolved = cleaned.get("detected_at"), cleaned.get("occurred_at"), cleaned.get("resolved_at")
        if detected and occurred and occurred > detected:
            self.add_error("occurred_at", "Non può essere successivo alla rilevazione.")
        if detected and resolved and resolved < detected:
            self.add_error("resolved_at", "Non può precedere la rilevazione.")
        if cleaned.get("significance_criteria") and not cleaned.get("is_significant"):
            self.add_error("is_significant", "Hai indicato un criterio di significatività: l'incidente è significativo.")
        return cleaned


class BackupRestoreTestForm(forms.ModelForm):
    """Prova di ripristino (ISO 27001 8.13): registro in Backup › Prove di ripristino."""

    class Meta:
        model = BackupRestoreTest
        fields = ["data", "sistema", "job", "cosa_ripristinato", "esito", "durata_minuti", "eseguito_da", "note", "allegato"]
        labels = {
            "data": "Data della prova", "sistema": "Sistema", "job": "Job di backup", "cosa_ripristinato": "Cosa è stato ripristinato",
            "esito": "Esito", "durata_minuti": "Durata (minuti)", "eseguito_da": "Eseguita da", "note": "Note", "allegato": "Allegato (facoltativo)",
        }
        widgets = {
            "data": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "cosa_ripristinato": forms.Textarea(attrs={"rows": 2}),
            "note": forms.Textarea(attrs={"rows": 2}),
        }

    ALLEGATO_ESTENSIONI = {".pdf", ".png", ".jpg", ".jpeg", ".txt", ".log", ".csv", ".docx", ".xlsx", ".mp4"}

    def clean_allegato(self):
        from core.upload_mime import UploadMimeValidationError, valida_per_estensione

        allegato = self.cleaned_data.get("allegato")
        if not allegato or not hasattr(allegato, "content_type"):
            return allegato  # nessun file nuovo
        try:
            valida_per_estensione(allegato, self.ALLEGATO_ESTENSIONI, max_bytes=10 * 1024 * 1024, label="Allegato")
        except UploadMimeValidationError as exc:
            raise ValidationError(f"{exc} Ammessi: PDF, immagini PNG/JPG, testo (TXT, LOG, CSV), Word, Excel.") from exc
        return allegato
