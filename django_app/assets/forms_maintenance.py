"""Form del nuovo dominio manutenzione (Piano / Applicazione / Occorrenza / Gruppi).

Modulo separato da ``forms.py`` di proposito: quel file ha gia' superato le 3.000
righe ed e' toccato da piu' rami in parallelo. Qui dentro sta solo il nuovo
dominio, cosi' resta leggibile e i conflitti di merge non si moltiplicano.

Regola di linguaggio: nella UI non compaiono mai "regola", "override",
"threshold", "scope". Si dice Piano, Applicazione, Personalizzazione, Esclusione,
Periodicita', Preavviso.
"""

from __future__ import annotations

from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from anagrafica.models import Fornitore
from core.form_fields import user_display_label

from .forms import _attach_input_css
from .upload_rules import clean_document_upload
from .models import (
    Asset,
    AssetCategory,
    AssetGroup,
    AssetGroupMembership,
    MaintenanceInterventionTemplate,
    MaintenanceOccurrence,
    MaintenancePlanAssignment,
)
from .services.recurrence import RECURRENCE_PRESETS

CUSTOM_PRESET = "custom"

_RECURRENCE_FIELDS = ("frequency", "interval", "weekday", "week_of_month", "day_of_month", "month_of_year")


def _active_users_queryset():
    from django.contrib.auth import get_user_model

    # ``first_name`` contiene il cognome (vedi ``core.legacy_utils._split_name``):
    # l'ordinamento segue l'etichetta mostrata, non i nomi dei campi.
    # Esclusi anche gli utenti con rapporto cessato (regola unica delle tendine persone).
    from core.persone_tendine import utenti_in_forza

    return utenti_in_forza(get_user_model().objects.all())


def _set_user_choices(field):
    """Popola un campo utente e ne mostra il nominativo al posto dello username."""
    field.queryset = _active_users_queryset()
    field.label_from_instance = user_display_label
    return field


class MaintenancePlanForm(forms.ModelForm):
    """Passo "Cosa": che lavoro e', chi lo fa di norma, serve un documento."""

    class Meta:
        model = MaintenanceInterventionTemplate
        fields = [
            "label",
            "code",
            "maintenance_type",
            "description",
            "estimated_duration_minutes",
            "required_materials",
            "execution_mode",
            "default_supplier",
            "default_assignee",
            "attachment_required",
            "schedule_anchor",
            "asset_category",
            "sort_order",
            "is_active",
        ]
        labels = {
            "label": "Nome del piano",
            "code": "Codice",
            "maintenance_type": "Tipo",
            "description": "Cosa va fatto",
            "estimated_duration_minutes": "Durata prevista (minuti)",
            "required_materials": "Materiali e attrezzature",
            "execution_mode": "Chi la esegue",
            "default_supplier": "Ditta esterna predefinita",
            "default_assignee": "Manutentore predefinito",
            "attachment_required": "Documento obbligatorio alla chiusura",
            "schedule_anchor": "Da quando riparte la periodicita",
            "asset_category": "Categoria di riferimento",
            "sort_order": "Ordine",
            "is_active": "Attivo",
        }
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "required_materials": forms.Textarea(attrs={"rows": 3}),
            "estimated_duration_minutes": forms.NumberInput(attrs={"min": 0, "step": 5}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["code"].required = False
        self.fields["code"].help_text = "Lascia vuoto: viene generato dal nome."
        self.fields["asset_category"].required = False
        self.fields["asset_category"].queryset = AssetCategory.objects.filter(
            Q(is_active=True) | Q(pk=getattr(self.instance, "asset_category_id", None))
        ).order_by("sort_order", "label", "id")
        self.fields["asset_category"].help_text = (
            "Facoltativa. Il perimetro reale lo decidono le assegnazioni del piano."
        )
        self.fields["default_supplier"].required = False
        self.fields["default_supplier"].queryset = Fornitore.objects.order_by("ragione_sociale")
        self.fields["default_assignee"].required = False
        _set_user_choices(self.fields["default_assignee"])
        self.fields["schedule_anchor"].required = False
        self.fields["schedule_anchor"].help_text = (
            "Lascia vuoto per il comportamento standard: le manutenzioni ordinarie ripartono dalla data di "
            "esecuzione, le scadenze amministrative restano ancorate alla scadenza teorica."
        )
        self.fields["attachment_required"].help_text = (
            "Sempre attivo sulle scadenze amministrative: senza il documento la scadenza non si chiude."
        )
        self.fields["estimated_duration_minutes"].required = False
        # Le scadenze amministrative non sono piani: si gestiscono da Manutenzione >
        # Scadenze amministrative. Il tipo resta solo sui piani che gia' lo hanno.
        admin_type = MaintenanceInterventionTemplate.TYPE_ADMINISTRATIVE
        if getattr(self.instance, "maintenance_type", "") != admin_type or not self.instance.pk:
            self.fields["maintenance_type"].choices = [
                choice for choice in self.fields["maintenance_type"].choices if choice[0] != admin_type
            ]
        _attach_input_css(self)

    def clean_label(self):
        label = (self.cleaned_data.get("label") or "").strip()
        if not label:
            raise ValidationError("Inserisci il nome del piano.")
        return label

    def clean_estimated_duration_minutes(self):
        return int(self.cleaned_data.get("estimated_duration_minutes") or 0)

    def clean_code(self):
        from django.utils.text import slugify

        code = (self.cleaned_data.get("code") or "").strip()
        if code:
            return code
        base = slugify(self.data.get(self.add_prefix("label"), ""))[:70] or "piano"
        candidate = base
        suffix = 2
        queryset = MaintenanceInterventionTemplate.objects.exclude(pk=self.instance.pk)
        while queryset.filter(code=candidate).exists():
            candidate = f"{base}-{suffix}"
            suffix += 1
        return candidate


class RecurrenceFormMixin:
    """Periodicita' scelta da un elenco leggibile, con la via d'uscita "personalizzata".

    Nessun utente deve comporre a mano sei campi (o peggio una cron) per dire
    "ogni trimestre": si sceglie un preset. I campi grezzi restano disponibili per
    i casi che i preset non coprono.
    """

    def _init_recurrence(self):
        choices = [(key, label) for key, label, _ in RECURRENCE_PRESETS]
        choices.append((CUSTOM_PRESET, "Personalizzata..."))
        self.fields["recurrence_preset"] = forms.ChoiceField(
            choices=choices,
            required=False,
            label="Periodicita",
            help_text="Scegli una periodicita; con 'Personalizzata' compila i campi qui sotto.",
        )
        for name in _RECURRENCE_FIELDS:
            if name in self.fields:
                self.fields[name].required = False
        self.fields["recurrence_preset"].initial = self._detect_preset()

    def _detect_preset(self) -> str:
        instance = getattr(self, "instance", None)
        if instance is None or instance.pk is None:
            return "monthly"
        current = {name: getattr(instance, name, None) for name in _RECURRENCE_FIELDS}
        for key, _label, spec in RECURRENCE_PRESETS:
            candidate = {name: spec.get(name) for name in _RECURRENCE_FIELDS}
            candidate["interval"] = spec.get("interval", 1)
            if all(current.get(name) == candidate.get(name) for name in _RECURRENCE_FIELDS):
                return key
        return CUSTOM_PRESET

    def _apply_recurrence_preset(self, cleaned: dict) -> dict:
        preset_key = cleaned.get("recurrence_preset") or CUSTOM_PRESET
        if preset_key == CUSTOM_PRESET:
            cleaned["interval"] = int(cleaned.get("interval") or 1)
            return cleaned
        spec = next((spec for key, _label, spec in RECURRENCE_PRESETS if key == preset_key), None)
        if spec is None:
            return cleaned
        for name in _RECURRENCE_FIELDS:
            cleaned[name] = spec.get(name) if name != "interval" else spec.get("interval", 1)
        return cleaned


class MaintenancePlanAssignmentForm(RecurrenceFormMixin, forms.ModelForm):
    """Passi "Dove", "Quando" e "Chi": su cosa si applica il piano e con che tempi."""

    class Meta:
        model = MaintenancePlanAssignment
        fields = [
            "target_type",
            "asset",
            "asset_group",
            "asset_category",
            "trigger_type",
            "meter_type",
            "meter_interval",
            "meter_warning_before",
            "meter_baseline",
            "frequency",
            "interval",
            "weekday",
            "week_of_month",
            "day_of_month",
            "month_of_year",
            "warning_days",
            "schedule_anchor",
            "first_due_date",
            "execution_mode",
            "supplier",
            "assigned_to",
            "auto_generate",
            "is_active",
            "notes",
        ]
        labels = {
            "trigger_type": "Quando scatta",
            "meter_type": "Contatore",
            "meter_interval": "Ogni (valore del contatore)",
            "meter_warning_before": "Preavviso (valore del contatore)",
            "meter_baseline": "Valore di partenza",
            "target_type": "Si applica a",
            "asset": "Asset",
            "asset_group": "Gruppo di asset",
            "asset_category": "Categoria di asset",
            "frequency": "Unita",
            "interval": "Ogni",
            "weekday": "Giorno della settimana",
            "week_of_month": "Settimana del mese",
            "day_of_month": "Giorno del mese",
            "month_of_year": "Mese",
            "warning_days": "Preavviso (giorni)",
            "schedule_anchor": "Da quando riparte la periodicita",
            "first_due_date": "Prima scadenza",
            "execution_mode": "Chi la esegue",
            "supplier": "Ditta esterna",
            "assigned_to": "Manutentore",
            "auto_generate": "Genera le scadenze automaticamente",
            "is_active": "Attiva",
            "notes": "Note",
        }
        widgets = {
            "first_due_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "notes": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, plan: MaintenanceInterventionTemplate | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.plan = plan or getattr(self.instance, "plan", None)
        if self.plan is not None:
            # Va agganciato ORA: la validazione del ModelForm chiama
            # instance.full_clean(), che senza piano fallisce su un campo che
            # l'utente non compila nemmeno.
            self.instance.plan = self.plan
        self._init_recurrence()

        self.fields["asset"].required = False
        self.fields["asset"].queryset = Asset.objects.order_by("asset_tag", "name")
        self.fields["asset_group"].required = False
        self.fields["asset_group"].queryset = AssetGroup.objects.filter(is_active=True).order_by("sort_order", "label")
        self.fields["asset_category"].required = False
        self.fields["asset_category"].queryset = AssetCategory.objects.filter(is_active=True).order_by(
            "sort_order", "label"
        )
        self.fields["supplier"].required = False
        self.fields["supplier"].queryset = Fornitore.objects.order_by("ragione_sociale")
        # Chi non sceglie resta «A calendario» (come prima di questo campo).
        self.fields["trigger_type"].required = False
        self.fields["assigned_to"].required = False
        _set_user_choices(self.fields["assigned_to"])
        self.fields["schedule_anchor"].required = False
        self.fields["execution_mode"].required = False
        self.fields["first_due_date"].help_text = (
            "Obbligatoria se l'asset non ha storico: senza, la manutenzione risulterebbe "
            "'mai eseguita' e non ci sarebbe modo di risolverla."
        )
        self.fields["warning_days"].help_text = "Da quanti giorni prima la manutenzione diventa pianificabile."
        _attach_input_css(self)

    def clean(self):
        cleaned = super().clean()
        cleaned = self._apply_recurrence_preset(cleaned)

        target_type = cleaned.get("target_type")
        # Solo il bersaglio scelto resta valorizzato: gli altri si azzerano qui,
        # cosi' cambiare "si applica a" nel form non lascia residui.
        keep = {
            MaintenancePlanAssignment.TARGET_ASSET: "asset",
            MaintenancePlanAssignment.TARGET_GROUP: "asset_group",
            MaintenancePlanAssignment.TARGET_CATEGORY: "asset_category",
        }.get(target_type)
        for name in ("asset", "asset_group", "asset_category"):
            if name != keep:
                cleaned[name] = None
        if keep and not cleaned.get(keep):
            self.add_error(keep, "Seleziona su cosa si applica il piano.")
        elif keep and self.plan is not None:
            # Il vincolo unico (piano + bersaglio) vale anche per le applicazioni
            # disattivate: senza questo controllo il salvataggio finiva in errore 500.
            doppione = (
                MaintenancePlanAssignment.objects.filter(
                    plan=self.plan, target_type=target_type, **{keep: cleaned.get(keep)}
                )
                .exclude(pk=self.instance.pk)
                .first()
            )
            if doppione is not None:
                stato = "attiva" if doppione.is_active else "disattivata"
                self.add_error(
                    keep,
                    f"Il piano è già applicato qui (applicazione {stato}): modificala o riattivala "
                    "dall'elenco «Assegnazioni» del piano invece di crearne un'altra.",
                )

        if not cleaned.get("trigger_type"):
            cleaned["trigger_type"] = MaintenancePlanAssignment.TRIGGER_CALENDAR
        if cleaned.get("trigger_type") == MaintenancePlanAssignment.TRIGGER_METER:
            # A contatore il calendario non serve: niente errori sui suoi campi.
            if not cleaned.get("meter_type"):
                self.add_error("meter_type", "Scegli il contatore (ore, km, cicli...).")
            interval = cleaned.get("meter_interval")
            if interval is None or interval <= 0:
                self.add_error("meter_interval", "Indica ogni quanto (valore maggiore di zero).")
        if not cleaned.get("first_due_date") and not self.instance.pk:
            cleaned["first_due_date"] = timezone.localdate()
        return cleaned

    def save(self, commit=True):
        assignment = super().save(commit=False)
        if self.plan is not None:
            assignment.plan = self.plan
        is_meter = self.cleaned_data.get("trigger_type") == MaintenancePlanAssignment.TRIGGER_METER
        for name in _RECURRENCE_FIELDS:
            value = self.cleaned_data.get(name)
            if is_meter and value in (None, ""):
                # Campi del calendario non compilati: restano i valori del modello.
                continue
            setattr(assignment, name, value)
        if commit:
            assignment.save()
        return assignment


class AssetPlanCustomizationForm(RecurrenceFormMixin, forms.ModelForm):
    """Dalla scheda asset: usa il gruppo / personalizza / escludi.

    Un utente che guarda una macchina non deve capire cosa sia un'"applicazione":
    deve poter dire che quella macchina si comporta diversamente, o che il piano
    non la riguarda.
    """

    MODE_INHERIT = "inherit"
    MODE_CUSTOM = "custom"
    MODE_EXCLUDE = "exclude"
    MODE_CHOICES = [
        (MODE_INHERIT, "Usa le impostazioni del gruppo"),
        (MODE_CUSTOM, "Personalizza per questo asset"),
        (MODE_EXCLUDE, "Escludi questo asset dal piano"),
    ]

    mode = forms.ChoiceField(choices=MODE_CHOICES, widget=forms.RadioSelect, label="Comportamento")

    class Meta:
        model = MaintenancePlanAssignment
        fields = [
            "frequency",
            "interval",
            "weekday",
            "week_of_month",
            "day_of_month",
            "month_of_year",
            "warning_days",
            "first_due_date",
            "notes",
        ]
        labels = {
            "interval": "Ogni",
            "frequency": "Unita",
            "warning_days": "Preavviso (giorni)",
            "first_due_date": "Prima scadenza",
            "notes": "Motivo / nota",
        }
        widgets = {
            "first_due_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "notes": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, plan=None, asset=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.plan = plan or getattr(self.instance, "plan", None)
        self.asset = asset or getattr(self.instance, "asset", None)
        # Piano, asset e bersaglio non sono campi del form: si fissano qui, prima
        # che _post_clean validi l'istanza.
        if self.plan is not None:
            self.instance.plan = self.plan
        if self.asset is not None:
            self.instance.asset = self.asset
        self.instance.target_type = MaintenancePlanAssignment.TARGET_ASSET
        self._init_recurrence()
        if self.instance.pk:
            self.fields["mode"].initial = self.MODE_EXCLUDE if self.instance.is_excluded else self.MODE_CUSTOM
        else:
            self.fields["mode"].initial = self.MODE_CUSTOM
        _attach_input_css(self)

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("mode") == self.MODE_CUSTOM:
            cleaned = self._apply_recurrence_preset(cleaned)
        return cleaned

    def save(self, commit=True):
        assignment = super().save(commit=False)
        assignment.plan = self.plan
        assignment.asset = self.asset
        assignment.target_type = MaintenancePlanAssignment.TARGET_ASSET
        assignment.asset_group = None
        assignment.asset_category = None
        mode = self.cleaned_data.get("mode")
        assignment.is_excluded = mode == self.MODE_EXCLUDE
        if not assignment.is_excluded:
            for name in _RECURRENCE_FIELDS:
                setattr(assignment, name, self.cleaned_data.get(name))
        if commit:
            assignment.save()
        return assignment


class AssetGroupForm(forms.ModelForm):
    members = forms.ModelMultipleChoiceField(
        queryset=Asset.objects.none(),
        required=False,
        label="Asset del gruppo",
        widget=forms.SelectMultiple(attrs={"size": 14}),
    )

    class Meta:
        model = AssetGroup
        fields = ["label", "code", "description", "sort_order", "is_active"]
        labels = {
            "label": "Nome del gruppo",
            "code": "Codice",
            "description": "Descrizione",
            "sort_order": "Ordine",
            "is_active": "Attivo",
        }
        widgets = {"description": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["code"].required = False
        self.fields["code"].help_text = "Lascia vuoto: viene generato dal nome."
        self.fields["members"].queryset = Asset.objects.order_by("asset_tag", "name")
        if self.instance.pk:
            self.fields["members"].initial = list(self.instance.assets.values_list("pk", flat=True))
        _attach_input_css(self)

    def clean_code(self):
        from django.utils.text import slugify

        code = (self.cleaned_data.get("code") or "").strip()
        if code:
            return code
        base = slugify(self.data.get(self.add_prefix("label"), ""))[:70] or "gruppo"
        candidate = base
        suffix = 2
        queryset = AssetGroup.objects.exclude(pk=self.instance.pk)
        while queryset.filter(code=candidate).exists():
            candidate = f"{base}-{suffix}"
            suffix += 1
        return candidate

    def save(self, commit=True, user=None):
        group = super().save(commit=commit)
        if not commit:
            return group
        wanted = {asset.pk for asset in self.cleaned_data.get("members", [])}
        current = set(group.assets.values_list("pk", flat=True))
        AssetGroupMembership.objects.filter(group=group, asset_id__in=current - wanted).delete()
        AssetGroupMembership.objects.bulk_create(
            [
                AssetGroupMembership(group=group, asset_id=asset_id, created_by=user)
                for asset_id in wanted - current
            ]
        )
        return group


class OccurrencePostponeForm(forms.Form):
    """Rinvio di UNA manutenzione: sposta la data operativa, non la scadenza originale."""

    new_date = forms.DateField(
        label="Rinvia al",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    reason = forms.CharField(
        label="Motivo del rinvio",
        max_length=255,
        widget=forms.TextInput(attrs={"placeholder": "Es. macchina in produzione, ricambio non disponibile"}),
    )

    def clean_reason(self):
        return (self.cleaned_data.get("reason") or "").strip()


# Una manutenzione si puo' registrare anche con una data futura (lavoro gia' fissato).
# Il limite serve solo a fermare un anno scritto male, che sposterebbe la scadenza successiva.
MAX_GIORNI_DATA_ESECUZIONE = 365
ERRORE_DATA_ESECUZIONE = "La data di esecuzione e' oltre un anno da oggi: controlla l'anno."


def data_esecuzione_troppo_avanti(data) -> bool:
    return (data - timezone.localdate()).days > MAX_GIORNI_DATA_ESECUZIONE


class OccurrenceCompletionForm(forms.Form):
    """Chiusura di UNA manutenzione su UN asset: la chiusura non e' mai di lotto."""

    completed_on = forms.DateField(
        label="Eseguita il",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    notes = forms.CharField(label="Note", required=False, widget=forms.Textarea(attrs={"rows": 3}))
    downtime_minutes = forms.IntegerField(
        label="Fermo macchina (minuti)", required=False, min_value=0, initial=0
    )
    report_received_at = forms.DateField(
        label="Rapporto ricevuto il",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    attachment = forms.FileField(label="Rapporto / documento", required=False)
    meter_value = forms.DecimalField(
        label="Valore del contatore", required=False, min_value=0, max_digits=12, decimal_places=2,
    )
    cost_eur = forms.DecimalField(label="Costo (€)", required=False, min_value=0, max_digits=10, decimal_places=2)
    duration_minutes = forms.IntegerField(label="Durata (minuti)", required=False, min_value=0)
    reference_code = forms.CharField(label="Numero del documento", required=False, max_length=120)
    document_issued_on = forms.DateField(
        label="Documento rilasciato il", required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )

    def __init__(self, *args, occurrence: MaintenanceOccurrence | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.occurrence = occurrence
        self.fields["completed_on"].initial = timezone.localdate()
        if occurrence is not None and occurrence.is_meter_based:
            # A contatore la prossima scadenza parte dal valore letto adesso: senza,
            # il piano non sa quando tornare.
            meter = occurrence.meter_for_completion
            self.fields["meter_value"].required = True
            if meter is not None:
                self.fields["meter_value"].initial = meter.current_value
                unit = meter.unit_label or meter.get_meter_type_display().lower()
                self.fields["meter_value"].label = f"Valore del contatore ({unit})"
                self.fields["meter_value"].help_text = (
                    f"Ultima lettura: {meter.current_value} · {meter.freshness_label}. "
                    "Se il valore e' diverso viene registrato anche come lettura."
                )
        else:
            del self.fields["meter_value"]
        if occurrence is not None and not occurrence.is_external:
            del self.fields["report_received_at"]
        if occurrence is not None and not occurrence.is_administrative:
            del self.fields["reference_code"], self.fields["document_issued_on"]
            if not occurrence.is_external:
                del self.fields["cost_eur"]
        if occurrence is not None and occurrence.attachment_required:
            self.fields["attachment"].help_text = (
                "Obbligatorio: senza il documento aggiornato questa scadenza non si chiude."
            )
        _attach_input_css(self)

    def clean_attachment(self):
        return clean_document_upload(self.cleaned_data.get("attachment"), label="Rapporto")

    def clean(self):
        cleaned = super().clean()
        occurrence = self.occurrence
        if occurrence is None:
            return cleaned
        if occurrence.attachment_required and not cleaned.get("attachment") and not occurrence.attachments.exists():
            self.add_error(
                "attachment",
                "Per completare questa scadenza e obbligatorio allegare il documento aggiornato.",
            )
        completed_on = cleaned.get("completed_on")
        if completed_on and data_esecuzione_troppo_avanti(completed_on):
            self.add_error("completed_on", ERRORE_DATA_ESECUZIONE)
        return cleaned


class OccurrenceQuickBulkForm(forms.Form):
    """Data delle manutenzioni segnate come fatte dalla barra di selezione. Vuota = oggi."""

    completed_on = forms.DateField(required=False)

    def clean_completed_on(self):
        completed_on = self.cleaned_data.get("completed_on") or timezone.localdate()
        if data_esecuzione_troppo_avanti(completed_on):
            raise forms.ValidationError(ERRORE_DATA_ESECUZIONE)
        return completed_on


class OccurrenceBulkCompletionForm(forms.Form):
    """Registrazione in blocco delle manutenzioni raccolte in UN ordine di lavoro.

    Non e' una chiusura di lotto: ogni occorrenza viene chiusa singolarmente e
    la sua prossima scadenza si calcola sul suo piano: qui si condivide solo
    *cosa si dichiara* (giorno, note, fermo), che su un intervento fatto in una
    sola uscita e' la stessa cosa per tutte le macchine.
    """

    completed_on = forms.DateField(
        label="Eseguite il",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    notes = forms.CharField(label="Note", required=False, widget=forms.Textarea(attrs={"rows": 2}))
    downtime_minutes = forms.IntegerField(
        label="Fermo macchina (minuti)", required=False, min_value=0
    )
    attachment = forms.FileField(
        label="Rapporto unico (opzionale)",
        required=False,
        help_text="Allegato a tutte le manutenzioni selezionate. Serve per quelle che lo richiedono.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["completed_on"].initial = timezone.localdate()
        _attach_input_css(self)

    def clean_attachment(self):
        return clean_document_upload(self.cleaned_data.get("attachment"), label="Rapporto unico")

    def clean_completed_on(self):
        completed_on = self.cleaned_data["completed_on"]
        if data_esecuzione_troppo_avanti(completed_on):
            raise forms.ValidationError(ERRORE_DATA_ESECUZIONE)
        return completed_on


class WorkOrderFromOccurrencesForm(forms.Form):
    """Raccolta di piu' manutenzioni dovute in un unico ordine di lavoro."""

    title = forms.CharField(label="Titolo", required=False, max_length=255)
    assigned_to = forms.ModelChoiceField(queryset=None, required=False, label="Assegna a")
    supplier = forms.ModelChoiceField(queryset=None, required=False, label="Ditta esterna")
    due_at = forms.DateField(
        label="Da concludere entro",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    split_by_asset = forms.BooleanField(
        label="Un intervento per asset e giorno (numerati X-1, X-2...)",
        required=False,
        initial=True,
        help_text="Tolto: un unico intervento con tutti gli asset selezionati.",
    )
    # Solo per "Crea OdL e chiudi intervento": il giorno in cui il lavoro e'
    # stato fatto. Vuoto = oggi.
    completed_on = forms.DateField(
        label="Eseguite il",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _set_user_choices(self.fields["assigned_to"])
        self.fields["supplier"].queryset = Fornitore.objects.order_by("ragione_sociale")
        self.fields["title"].help_text = "Lascia vuoto per generarlo dal piano e dal numero di asset."
        self.fields["completed_on"].initial = timezone.localdate()
        _attach_input_css(self)

    def clean_completed_on(self):
        completed_on = self.cleaned_data.get("completed_on")
        if completed_on and data_esecuzione_troppo_avanti(completed_on):
            raise forms.ValidationError(ERRORE_DATA_ESECUZIONE)
        return completed_on


class WorkOrderBulkForm(forms.Form):
    """Azione su piu' OdL selezionati nella Panoramica (assegnazione)."""

    assigned_to = forms.ModelChoiceField(queryset=None, required=False, label="Assegna a")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _set_user_choices(self.fields["assigned_to"])
        _attach_input_css(self)


class ExecutionDayForm(forms.Form):
    execution_date = forms.DateField(
        label="Giornata",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["execution_date"].initial = timezone.localdate()
        _attach_input_css(self)


class FollowUpForm(forms.Form):
    """Follow-up di un'anomalia trovata durante la manutenzione.

    "Manutenzione eseguita" e "problema risolto" restano due cose distinte: la
    periodicita' avanza lo stesso, il problema diventa un intervento a parte.
    """

    title = forms.CharField(label="Titolo", max_length=255)
    reason = forms.CharField(label="Anomalia rilevata", widget=forms.Textarea(attrs={"rows": 3}))
    assigned_to = forms.ModelChoiceField(queryset=None, required=False, label="Assegna a")
    due_at = forms.DateField(
        label="Da verificare entro",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _set_user_choices(self.fields["assigned_to"])
        _attach_input_css(self)


def category_filter_choices() -> list[tuple[str, str]]:
    """Famiglie (categorie radice) seguite dalle loro sottocategorie, indentate."""
    categories = list(AssetCategory.objects.filter(is_active=True).order_by("sort_order", "label"))
    children: dict[int | None, list[AssetCategory]] = {}
    active_ids = {category.id for category in categories}
    for category in categories:
        # Una sottocategoria con il genitore disattivato sale a famiglia: non sparisce.
        parent_id = category.parent_id if category.parent_id in active_ids else None
        children.setdefault(parent_id, []).append(category)
    choices: list[tuple[str, str]] = []

    def walk(parent_id, depth):
        for category in children.get(parent_id, []):
            choices.append((str(category.id), f"{'— ' * depth}{category.label}"))
            if depth < 4:
                walk(category.id, depth + 1)

    walk(None, 0)
    return choices


def category_with_descendants(category_id: int) -> set[int]:
    """L'id della categoria piu' tutti i discendenti (albero poco profondo: una
    query per livello)."""
    ids = {category_id}
    frontier = {category_id}
    for _ in range(5):
        frontier = set(
            AssetCategory.objects.filter(parent_id__in=frontier).exclude(id__in=ids).values_list("id", flat=True)
        )
        if not frontier:
            break
        ids |= frontier
    return ids


class OccurrenceFilterForm(forms.Form):
    """Filtri condivisi da "Da fare", "Scadenze" e dashboard responsabile."""

    WINDOW_CHOICES = [
        ("", "Tutte"),
        ("overdue", "Scadute"),
        ("7", "Entro 7 giorni"),
        ("30", "Entro 30 giorni"),
        ("90", "Entro 90 giorni"),
    ]
    TYPE_CHOICES = [
        ("", "Tutti i tipi"),
        ("ordinary", "Ordinarie"),
        ("administrative", "Amministrative"),
    ]
    MODE_CHOICES = [
        ("", "Interne ed esterne"),
        ("INTERNAL", "Interne"),
        ("EXTERNAL", "Esterne"),
    ]
    PLANNING_CHOICES = [
        ("", "Con e senza interventi"),
        ("unplanned", "Senza intervento"),
        ("planned", "Gia in un intervento"),
    ]

    q = forms.CharField(label="Cerca", required=False)
    window = forms.ChoiceField(choices=WINDOW_CHOICES, required=False, label="Scadenza")
    plan = forms.ModelChoiceField(queryset=None, required=False, label="Piano", empty_label="Tutti i piani")
    group = forms.ModelChoiceField(queryset=None, required=False, label="Gruppo", empty_label="Tutti i gruppi")
    asset = forms.ModelChoiceField(queryset=None, required=False, label="Asset", empty_label="Tutti gli asset")
    # Famiglia o categoria d'inventario: e' il raggruppamento che l'officina usa
    # davvero (carroponti, CNC, compressori...). Scegliere una famiglia include
    # tutte le sue sottocategorie.
    category = forms.ChoiceField(choices=[], required=False, label="Famiglia")
    reparto = forms.ChoiceField(choices=[], required=False, label="Reparto")
    plan_type = forms.ChoiceField(choices=TYPE_CHOICES, required=False, label="Tipo")
    execution_mode = forms.ChoiceField(choices=MODE_CHOICES, required=False, label="Esecuzione")
    planning = forms.ChoiceField(choices=PLANNING_CHOICES, required=False, label="Pianificazione")
    assignee = forms.ModelChoiceField(queryset=None, required=False, label="Assegnatario", empty_label="Chiunque")
    supplier = forms.ModelChoiceField(queryset=None, required=False, label="Fornitore", empty_label="Tutti")
    report_missing = forms.BooleanField(required=False, label="Solo rapporto mancante")
    # Filtro avanzato: le viste temporali mostrano cio' che resta da gestire, e le
    # concluse vivono nello Storico. Chi vuole vedere anche quelle dentro la stessa
    # finestra lo chiede: il default resta operativo.
    include_done = forms.BooleanField(required=False, label="Includi concluse")

    # I quattro filtri che si usano ogni giorno restano a vista; gli altri stanno
    # sotto "Filtri avanzati". Nessuno viene tolto: cambia solo cosa si vede prima.
    SIMPLE_FIELDS = ("q", "category", "reparto", "assignee", "window")
    # Campi che la pagina mostra come schede invece che nel pannello filtri (es.
    # Scadenzario: finestra temporale e tipologia). Restano nel form, e quindi
    # nella query string, ma non compaiono due volte.
    tab_fields: tuple[str, ...] = ()

    @property
    def simple_fields(self):
        return [self[name] for name in self.SIMPLE_FIELDS if name in self.fields and name not in self.tab_fields]

    @property
    def advanced_fields(self):
        return [
            self[name] for name in self.fields if name not in self.SIMPLE_FIELDS and name not in self.tab_fields
        ]

    @property
    def hidden_tab_fields(self):
        return [self[name] for name in self.tab_fields if name in self.fields]

    @property
    def advanced_active(self) -> bool:
        """True se almeno un filtro avanzato e' valorizzato: il pannello si apre da
        solo, altrimenti un filtro attivo resterebbe nascosto e la lista sembrerebbe
        semplicemente vuota."""
        return any(self.data.get(field.name) for field in self.advanced_fields)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # select_related: ogni voce mostra «categoria - piano» (prima 53 query per la tendina).
        self.fields["plan"].queryset = MaintenanceInterventionTemplate.objects.filter(is_active=True).select_related(
            "asset_category"
        ).order_by("sort_order", "label")
        groups = AssetGroup.objects.filter(is_active=True).order_by("sort_order", "label")
        if groups.exists():
            self.fields["group"].queryset = groups
        else:
            # Nessun gruppo definito: un menu a tendina vuoto e' solo rumore.
            del self.fields["group"]
        self.fields["asset"].queryset = Asset.objects.order_by("asset_tag", "name")
        _set_user_choices(self.fields["assignee"])
        self.fields["supplier"].queryset = Fornitore.objects.order_by("ragione_sociale")
        reparti = (
            Asset.objects.exclude(reparto="")
            .values_list("reparto", flat=True)
            .order_by("reparto")
            .distinct()
        )
        self.fields["reparto"].choices = [("", "Tutti i reparti")] + [(value, value) for value in reparti]
        self.fields["category"].choices = [("", "Tutte le famiglie")] + category_filter_choices()
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "")
        _attach_input_css(self)


class MaintenanceHistoryImportForm(forms.Form):
    """Caricamento del foglio storico. La validazione vera e' riga per riga, in anteprima."""

    file = forms.FileField(
        label="File dello storico",
        help_text="Excel (.xlsx) o CSV con le colonne: asset · piano · ultima esecuzione · note.",
        widget=forms.ClearableFileInput(attrs={"accept": ".xlsx,.csv,.txt"}),
    )

    def clean_file(self):
        uploaded = self.cleaned_data["file"]
        name = (uploaded.name or "").lower()
        if not name.endswith((".xlsx", ".csv", ".txt")):
            raise forms.ValidationError("Formato non supportato: servono .xlsx o .csv.")
        if uploaded.size > 8 * 1024 * 1024:
            raise forms.ValidationError("File troppo grande (massimo 8 MB).")
        return uploaded
