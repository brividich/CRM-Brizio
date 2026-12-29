from __future__ import annotations

from collections import defaultdict
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from core.persone_tendine import utenti_in_forza as _utenti_in_forza
from django import forms
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from anagrafica.models import Fornitore, FornitoreDocumento
from core.form_fields import user_display_label
from schede_sicurezza.forms import ProdottoChimicoForm
from schede_sicurezza.models import ProdottoChimico

from .maintenance import build_workorder_prefill_payload, get_applicable_assistance_contracts, resolve_asset_maintenance_rules
from .upload_rules import clean_image_upload
from .models import IT_DEVICE_TYPES as _IT_DEVICE_TYPES
from .models import (
    Asset,
    AssetEndpoint,
    AssetAdministrativeDeadline,
    AssetCategory,
    AssetCategoryField,
    AssetComponent,
    AssetCustomField,
    AssetLabelTemplate,
    AssistanceContract,
    MaintenanceChecklistStep,
    MaintenanceInterventionTemplate,
    MaintenanceRule,
    MaintenanceRuleAssetOverride,
    PeriodicVerification,
    PlantLayout,
    PlantLayoutArea,
    PlantLayoutMarker,
    SoftwareLicense,
    SoftwareLicenseRenewal,
    WorkMachine,
    WorkOrder,
)


ASSIGNMENT_MODE_EMPLOYEE = "employee"
ASSIGNMENT_MODE_DEPARTMENT = "department"
ASSIGNMENT_MODE_CHOICES = [
    (ASSIGNMENT_MODE_EMPLOYEE, "Dipendente anagrafica"),
    (ASSIGNMENT_MODE_DEPARTMENT, "Reparto"),
]


def _parse_legacy_date(value) -> date | None:
    """Converte un valore (date/datetime/stringa ISO o gg/mm/aaaa) in date, o None."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        row = value.strip()
        if not row:
            return None
        for parser in ("%Y-%m-%d", "%d/%m/%Y"):
            try:
                return datetime.strptime(row, parser).date()
            except ValueError:
                continue
    return None


def _attach_input_css(form: forms.Form | forms.ModelForm) -> None:
    for field in form.fields.values():
        widget = field.widget
        css = widget.attrs.get("class", "")
        widget.attrs["class"] = f"{css} input".strip()


MESSAGGIO_REPARTO_OBBLIGATORIO = (
    "Indica il reparto di installazione: per un asset non IT decide chi ne risponde "
    "(il caporeparto) e chi ne vede manutenzioni, interventi e verifiche."
)


def _richiedi_reparto(form, cleaned_data, *, non_it: bool) -> None:
    """Asset non IT senza reparto di installazione: errore sul campo «Reparto»."""
    if non_it and not str(cleaned_data.get("reparto") or "").strip():
        form.add_error("reparto", MESSAGGIO_REPARTO_OBBLIGATORIO)


class AssetAssignmentChooserMixin(forms.Form):
    assignment_mode = forms.ChoiceField(
        required=False,
        label="Tipo assegnazione",
        choices=ASSIGNMENT_MODE_CHOICES,
        initial=ASSIGNMENT_MODE_EMPLOYEE,
        widget=forms.RadioSelect,
    )
    assignment_employee_id = forms.CharField(required=False, label="Dipendente anagrafica")
    assignment_department_value = forms.CharField(required=False, label="Reparto")
    include_in_plant_layout = forms.BooleanField(required=False, label="Inserisci nella piantina")

    def _pop_assignment_kwargs(self, kwargs) -> None:
        self.assignment_employee_choices = kwargs.pop("assignment_employee_choices", None) or []
        self.assignment_employee_details = kwargs.pop("assignment_employee_details", None) or {}
        self.assignment_department_choices = kwargs.pop("assignment_department_choices", None) or []
        self.default_include_in_plant_layout = bool(kwargs.pop("default_include_in_plant_layout", False))

    def _setup_assignment_chooser_fields(self) -> None:
        if "assignment_employee_id" in self.fields:
            self.fields["assignment_employee_id"].widget = forms.Select(
                choices=[("", "Cerca e seleziona dipendente..."), *self.assignment_employee_choices],
                attrs={"data-assignment-employee": "1"},
            )
            self.fields["assignment_employee_id"].help_text = (
                "I nominativi arrivano dall'anagrafica dipendenti; la selezione compila assegnatario e reparto."
            )
        if "assignment_department_value" in self.fields:
            self.fields["assignment_department_value"].widget.attrs.update(
                {
                    "list": "list_assignment_departments",
                    "placeholder": "Es. CN5, CED, Produzione",
                    "data-assignment-department": "1",
                }
            )
            self.fields["assignment_department_value"].help_text = (
                "Usalo per macchine, totem o asset condivisi da un reparto intero."
            )
        if "assignment_mode" in self.fields:
            current_mode = ASSIGNMENT_MODE_DEPARTMENT if self.initial.get("assignment_department_value") else ASSIGNMENT_MODE_EMPLOYEE
            self.initial.setdefault("assignment_mode", current_mode)
        self.initial.setdefault("include_in_plant_layout", self.default_include_in_plant_layout)

    def _validate_assignment_chooser(self, cleaned_data: dict) -> dict:
        mode = cleaned_data.get("assignment_mode") or ASSIGNMENT_MODE_EMPLOYEE
        employee_id = str(cleaned_data.get("assignment_employee_id") or "").strip()
        if mode == ASSIGNMENT_MODE_EMPLOYEE and employee_id and employee_id not in self.assignment_employee_details:
            self.add_error("assignment_employee_id", "Seleziona un dipendente valido dall'anagrafica.")
        if mode == ASSIGNMENT_MODE_DEPARTMENT:
            reparto = str(cleaned_data.get("assignment_department_value") or "").strip()
            if not reparto:
                self.add_error("assignment_department_value", "Indica il reparto da assegnare.")
        return cleaned_data

    def _apply_assignment_chooser(self, instance: Asset) -> None:
        mode = self.cleaned_data.get("assignment_mode") or ASSIGNMENT_MODE_EMPLOYEE
        if mode == ASSIGNMENT_MODE_EMPLOYEE:
            employee_id = str(self.cleaned_data.get("assignment_employee_id") or "").strip()
            details = self.assignment_employee_details.get(employee_id, {})
            if employee_id and details:
                instance.assignment_to = str(details.get("display_name") or "").strip()[:200]
                instance.assignment_reparto = str(details.get("reparto") or "").strip()[:120]
                if not (self.cleaned_data.get("assignment_location") or "").strip():
                    instance.assignment_location = instance.assignment_reparto
                legacy_user_id = details.get("legacy_user_id")
                instance.assigned_legacy_user_id = int(legacy_user_id) if str(legacy_user_id or "").isdigit() else None
            elif not employee_id:
                instance.assigned_legacy_user_id = None
        else:
            reparto = str(self.cleaned_data.get("assignment_department_value") or "").strip()[:120]
            if reparto:
                instance.assignment_to = f"Reparto {reparto}"[:200]
                instance.assignment_reparto = reparto
                if not (self.cleaned_data.get("assignment_location") or "").strip():
                    instance.assignment_location = reparto
                instance.assigned_legacy_user_id = None
            else:
                instance.assigned_legacy_user_id = None



HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


class AssetCategoryFieldMixin:
    CATEGORY_STORAGE_KEY = "_category_fields"

    def _category_field_form_name(self, code: str) -> str:
        return f"category__{code}"

    def _category_bool(self, value) -> bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "si", "s", "on"}
        return bool(value)

    def _category_date(self, value) -> date | None:
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        if isinstance(value, str):
            row = value.strip()
            if not row:
                return None
            for parser in ("%Y-%m-%d", "%d/%m/%Y"):
                try:
                    return datetime.strptime(row, parser).date()
                except ValueError:
                    continue
        return None

    def _category_value_from_extra(self, field_def: AssetCategoryField):
        raw = self._original_category_values.get(field_def.code, None)
        if field_def.field_type == AssetCategoryField.TYPE_BOOL:
            return self._category_bool(raw)
        if field_def.field_type == AssetCategoryField.TYPE_DATE:
            return self._category_date(raw)
        if field_def.field_type == AssetCategoryField.TYPE_NUMBER:
            return "" if raw in (None, "") else str(raw)
        return "" if raw is None else str(raw)

    def _normalize_category_value(self, field_def: AssetCategoryField, value):
        if field_def.field_type == AssetCategoryField.TYPE_BOOL:
            return bool(value)
        if field_def.field_type == AssetCategoryField.TYPE_DATE:
            if isinstance(value, datetime):
                return value.date().isoformat()
            if isinstance(value, date):
                return value.isoformat()
            return str(value or "").strip()
        if field_def.field_type == AssetCategoryField.TYPE_NUMBER:
            if value in (None, ""):
                return ""
            return str(value).strip()
        return str(value or "").strip()[:4000]

    def _build_category_form_field(self, field_def: AssetCategoryField):
        if field_def.field_type == AssetCategoryField.TYPE_NUMBER:
            field = forms.DecimalField(
                required=False,
                label=field_def.label,
                max_digits=16,
                decimal_places=2,
            )
        elif field_def.field_type == AssetCategoryField.TYPE_DATE:
            field = forms.DateField(
                required=False,
                label=field_def.label,
                input_formats=["%Y-%m-%d", "%d/%m/%Y"],
                widget=forms.DateInput(attrs={"type": "date"}),
            )
        elif field_def.field_type == AssetCategoryField.TYPE_BOOL:
            field = forms.BooleanField(required=False, label=field_def.label)
        elif field_def.field_type == AssetCategoryField.TYPE_TEXTAREA:
            field = forms.CharField(
                required=False,
                label=field_def.label,
                max_length=4000,
                widget=forms.Textarea(attrs={"rows": 3}),
            )
        else:
            field = forms.CharField(required=False, label=field_def.label, max_length=500)

        field.help_text = field_def.help_text
        field.widget.attrs["data-category-field"] = "1"
        field.widget.attrs["data-category-id"] = str(field_def.category_id)
        if field_def.placeholder:
            field.widget.attrs["placeholder"] = field_def.placeholder
        return field

    def _setup_category_fields(self, *, work_machine_only: bool) -> None:
        current_category_id = getattr(self.instance, "asset_category_id", None) or 0
        category_qs = AssetCategory.objects.filter(is_active=True)
        if work_machine_only:
            category_qs = category_qs.filter(base_asset_type=Asset.TYPE_WORK_MACHINE)
        else:
            # Macchine di lavoro e Prodotti chimici hanno un form dedicato (asset_type
            # coerente e obbligatorio: Macchina di lavoro, Prodotto chimico). Escluse
            # dal form Assets generico perche' un asset chimico creato di qui non passa
            # da schede_sicurezza (niente scheda SDS, niente pittogrammi) e finisce con
            # il trattamento da asset di produzione (numero interno, manutenzione,
            # contratti) che per un prodotto chimico non ha senso.
            # Un bene gia' esistente puo' invece passare a una categoria di macchine di lavoro
            # (es. una CNC finita nella categoria padre «CNC»): diventa Macchina di lavoro e la
            # scheda macchina si completa subito dopo nel form dedicato (asset_edit).
            escluse = [Asset.TYPE_CHEMICAL]
            if not getattr(self.instance, "pk", None):
                escluse.append(Asset.TYPE_WORK_MACHINE)
            category_qs = category_qs.exclude(base_asset_type__in=escluse)

        category_ids = list(category_qs.values_list("id", flat=True))
        if current_category_id and current_category_id not in category_ids:
            category_ids.append(current_category_id)
        self.category_queryset = AssetCategory.objects.filter(pk__in=category_ids).order_by("sort_order", "label", "id")
        if "asset_category" in self.fields:
            self.fields["asset_category"].queryset = self.category_queryset
            self.fields["asset_category"].help_text = "Se selezioni una categoria, vengono caricati i campi dedicati."
        if "asset_type" in self.fields:
            self.fields["asset_type"].help_text = (
                "Famiglia tecnica usata dal sistema. Se scegli una categoria asset, questo valore viene allineato automaticamente."
            )

        raw_category_values = self._original_extra_columns.get(self.CATEGORY_STORAGE_KEY, {})
        self._original_category_values = dict(raw_category_values) if isinstance(raw_category_values, dict) else {}
        self.category_fields = list(
            AssetCategoryField.objects.select_related("category")
            .filter(
                Q(category_id__in=category_ids),
                Q(is_active=True),
                Q(show_in_form=True),
            )
            .order_by("category__sort_order", "category__label", "sort_order", "label", "id")
        )

        grouped_field_names: dict[int, list[str]] = defaultdict(list)
        self.category_dynamic_field_names: list[str] = []
        self.category_field_groups: list[dict[str, object]] = []

        for field_def in self.category_fields:
            field_name = self._category_field_form_name(field_def.code)
            self.fields[field_name] = self._build_category_form_field(field_def)
            self.initial[field_name] = self._category_value_from_extra(field_def)
            self.category_dynamic_field_names.append(field_name)
            grouped_field_names[field_def.category_id].append(field_name)

        for category in self.category_queryset:
            field_names = grouped_field_names.get(category.id, [])
            if not field_names:
                continue
            self.category_field_groups.append(
                {
                    "category": category,
                    "field_names": field_names,
                }
            )

    def _validate_category_fields(self, cleaned_data: dict) -> dict:
        selected_category = cleaned_data.get("asset_category")
        if not selected_category:
            return cleaned_data
        for field_def in self.category_fields:
            if field_def.category_id != selected_category.id:
                continue
            if not field_def.is_required or field_def.field_type == AssetCategoryField.TYPE_BOOL:
                continue
            value = cleaned_data.get(self._category_field_form_name(field_def.code))
            if value in (None, ""):
                self.add_error(
                    self._category_field_form_name(field_def.code),
                    "Compila questo campo per la categoria selezionata.",
                )
        return cleaned_data

    def _apply_category_values(self, next_extra: dict[str, object], cleaned_data: dict) -> dict[str, object]:
        category_values = dict(self._original_category_values)
        selected_category = cleaned_data.get("asset_category")
        if selected_category:
            for field_def in self.category_fields:
                if field_def.category_id != selected_category.id:
                    continue
                field_name = self._category_field_form_name(field_def.code)
                value = self._normalize_category_value(field_def, cleaned_data.get(field_name))
                if field_def.field_type == AssetCategoryField.TYPE_BOOL:
                    category_values[field_def.code] = bool(value)
                elif value not in ("", None):
                    category_values[field_def.code] = value
                else:
                    category_values.pop(field_def.code, None)
        if category_values:
            next_extra[self.CATEGORY_STORAGE_KEY] = category_values
        else:
            next_extra.pop(self.CATEGORY_STORAGE_KEY, None)
        return next_extra


class AssetForm(AssetAssignmentChooserMixin, AssetCategoryFieldMixin, forms.ModelForm):
    asset_tag = forms.CharField(required=False)
    usa_cartelle_categoria = forms.BooleanField(
        required=False,
        initial=True,
        label="Usa le cartelle documento della categoria",
        help_text="Togli la spunta se a questo asset bastano le 3 cartelle di base e le sue: "
        "le cartelle della categoria si aggiungono poi una per una dai Documenti.",
    )
    network_ip = forms.CharField(required=False, label="IP", max_length=80)
    network_switch_name = forms.CharField(required=False, label="Switch", max_length=120)
    network_switch_port = forms.CharField(required=False, label="Porta SW", max_length=120)
    network_patch_panel_port = forms.CharField(required=False, label="Porta patch panel", max_length=120)
    network_mac = forms.CharField(
        required=False, label="MAC", max_length=32,
        help_text="Es. aa:bb:cc:dd:ee:ff. Si confronta con il MAC letto via SNMP.",
    )
    periodic_verification_ids = forms.ModelMultipleChoiceField(
        required=False,
        queryset=PeriodicVerification.objects.none(),
        label="Manutenzione periodica",
        widget=forms.SelectMultiple(attrs={"size": 6}),
    )

    class Meta:
        model = Asset
        fields = [
            "asset_tag",
            "internal_number",
            "name",
            "acronimo",
            "asset_category",
            "reparto",
            "manufacturer",
            "model",
            "serial_number",
            "status",
            "purchase_date",
            "production_date",
            "warranty_end",
            "assignment_to",
            "assignment_reparto",
            "assignment_location",
            "notes",
            "foto_targhetta",
            "part_145",
        ]
        labels = {
            "asset_tag": "Tag bene",
            "internal_number": "Numero interno",
            "acronimo": "Acronimo",
            "name": "Nome bene",
            "asset_category": "Categoria asset",
            "reparto": "Reparto",
            "manufacturer": "Produttore",
            "model": "Modello",
            "serial_number": "Numero seriale",
            "status": "Stato",
            "purchase_date": "Data acquisto",
            "production_date": "Data fabbricazione",
            "warranty_end": "Fine garanzia",
            "assignment_to": "Assegnato a",
            "assignment_reparto": "Reparto assegnazione",
            "assignment_location": "Posizione assegnazione",
            "notes": "Note",
            "foto_targhetta": "Foto targhetta",
            "part_145": "Rientra in PART 145",
        }
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 4}),
            "purchase_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "production_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "warranty_end": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "foto_targhetta": forms.ClearableFileInput(attrs={"accept": "image/*"}),
        }

    def clean_asset_tag(self):
        return (self.cleaned_data.get("asset_tag") or "").strip()

    def clean_foto_targhetta(self):
        upload = self.cleaned_data.get("foto_targhetta")
        # Se non e' un nuovo upload (campo invariato o rimozione), non validare oltre.
        if not upload or not hasattr(upload, "name"):
            return upload
        ext = Path(getattr(upload, "name", "") or "").suffix.lower()
        if ext not in {".png", ".jpg", ".jpeg", ".webp"}:
            raise forms.ValidationError("Carica un'immagine PNG, JPG o WEBP.")
        size = int(getattr(upload, "size", 0) or 0)
        if size > 10 * 1024 * 1024:
            raise forms.ValidationError("La foto targhetta non puo superare 10 MB.")
        return clean_image_upload(upload, max_bytes=10 * 1024 * 1024, label="Foto targhetta")

    def _custom_field_form_name(self, code: str) -> str:
        return f"extra__{code}"

    def _custom_bool(self, value) -> bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "si", "s", "on"}
        return bool(value)

    def _custom_date(self, value) -> date | None:
        return _parse_legacy_date(value)

    def _custom_value_from_extra(self, field_def: AssetCustomField):
        raw = self._original_extra_columns.get(field_def.code, None)
        if raw is None:
            raw = self._original_extra_columns.get(field_def.label, None)
        if field_def.field_type == AssetCustomField.TYPE_BOOL:
            return self._custom_bool(raw)
        if field_def.field_type == AssetCustomField.TYPE_DATE:
            return self._custom_date(raw)
        if field_def.field_type == AssetCustomField.TYPE_NUMBER:
            return "" if raw in (None, "") else str(raw)
        return "" if raw is None else str(raw)

    def _normalize_custom_value(self, field_def: AssetCustomField, value):
        if field_def.field_type == AssetCustomField.TYPE_BOOL:
            return bool(value)
        if field_def.field_type == AssetCustomField.TYPE_DATE:
            if isinstance(value, datetime):
                return value.date().isoformat()
            if isinstance(value, date):
                return value.isoformat()
            row = str(value or "").strip()
            return row
        if field_def.field_type == AssetCustomField.TYPE_NUMBER:
            if value in (None, ""):
                return ""
            return str(value).strip()
        return str(value or "").strip()[:500]

    def save(self, commit=True):
        instance: Asset = super().save(commit=False)
        selected_category = self.cleaned_data.get("asset_category")
        if selected_category and selected_category.base_asset_type not in (
            Asset.TYPE_WORK_MACHINE, Asset.TYPE_CHEMICAL,
        ):
            instance.asset_type = selected_category.base_asset_type
        elif selected_category and selected_category.base_asset_type == Asset.TYPE_WORK_MACHINE and instance.pk:
            instance.asset_type = Asset.TYPE_WORK_MACHINE  # bene esistente spostato tra le macchine di lavoro
        next_extra: dict[str, object] = {}
        for key, value in self._original_extra_columns.items():
            keep_key = True
            for field_def in self.custom_fields:
                if key == field_def.code or key == field_def.label:
                    keep_key = False
                    break
            if keep_key:
                next_extra[key] = value

        for field_def in self.custom_fields:
            field_name = self._custom_field_form_name(field_def.code)
            value = self._normalize_custom_value(field_def, self.cleaned_data.get(field_name))
            if field_def.field_type == AssetCustomField.TYPE_BOOL:
                next_extra[field_def.code] = bool(value)
            elif value not in ("", None):
                next_extra[field_def.code] = value

        next_extra = self._apply_category_values(next_extra, self.cleaned_data)
        # Le date acquisto/produzione sono ora campi nativi: se valorizzate, scarta
        # l'eventuale copia storica in extra_columns per evitare un doppione divergente.
        for native_field in ("purchase_date", "production_date"):
            if getattr(instance, native_field, None):
                next_extra.pop(native_field, None)
        from .services import cartelle_asset

        sc = cartelle_asset.scelte(instance) if instance.pk else cartelle_asset.scelte(None)
        sc["senza_categoria"] = not self.cleaned_data.get("usa_cartelle_categoria", True)
        next_extra = cartelle_asset.con_scelte(next_extra, sc)
        instance.extra_columns = next_extra
        self._apply_assignment_chooser(instance)
        if commit:
            instance.save()
            self._save_network_endpoint(instance)
            self.save_m2m()
            instance.periodic_verifications.set(self.cleaned_data.get("periodic_verification_ids") or [])
        return instance

    def _save_network_endpoint(self, instance: Asset) -> None:
        endpoint = instance.endpoints.order_by("mezzo", "id").first()
        values = {
            "ip": (self.cleaned_data.get("network_ip") or "").strip() or None,
            "switch_name": (self.cleaned_data.get("network_switch_name") or "").strip(),
            "switch_port": (self.cleaned_data.get("network_switch_port") or "").strip(),
            # Il modello storico chiama questo dato `punto`; nell'inventario
            # IT viene usato per la porta del patch panel.
            "punto": (self.cleaned_data.get("network_patch_panel_port") or "").strip(),
            "mac": self.cleaned_data.get("network_mac") or "",
        }
        if endpoint is None:
            if not any(values.values()):
                return
            endpoint = AssetEndpoint(asset=instance, endpoint_name="Collegamento principale")
        for name, value in values.items():
            setattr(endpoint, name, value)
        endpoint.save()

    def __init__(self, *args, **kwargs):
        custom_fields = kwargs.pop("custom_fields", None)
        list_suggestions = kwargs.pop("list_suggestions", None) or {}
        self._pop_assignment_kwargs(kwargs)
        super().__init__(*args, **kwargs)
        self.custom_fields = list(
            custom_fields
            if custom_fields is not None
            else AssetCustomField.objects.filter(is_active=True).order_by("sort_order", "id")
        )
        self.base_field_names = list(self.Meta.fields)
        self.dynamic_field_names: list[str] = []
        self.verification_field_names = ["periodic_verification_ids"]
        self._original_extra_columns = (
            dict(self.instance.extra_columns)
            if self.instance and self.instance.pk and isinstance(self.instance.extra_columns, dict)
            else {}
        )
        self._setup_category_fields(work_machine_only=False)
        if self.instance and self.instance.pk:
            from .services.cartelle_asset import scelte as _scelte_cartelle

            self.fields["usa_cartelle_categoria"].initial = not _scelte_cartelle(self.instance)["senza_categoria"]
        self.it_network_category_ids: list[int] = []
        it_network_types = {
            Asset.TYPE_PC, Asset.TYPE_NOTEBOOK, Asset.TYPE_SERVER, Asset.TYPE_VM,
            Asset.TYPE_FIREWALL, Asset.TYPE_STAMPANTE, Asset.TYPE_HW, Asset.TYPE_FONIA,
            Asset.TYPE_CCTV,
        }
        from .services.asset_catalog_import import classify_asset_type

        for category in self.category_queryset.select_related("parent"):
            category_type = category.base_asset_type
            current = category
            seen = set()
            while category_type == Asset.TYPE_OTHER and current and current.pk not in seen:
                seen.add(current.pk)
                category_type = classify_asset_type(current.label)
                current = current.parent
            if category_type in it_network_types:
                self.it_network_category_ids.append(category.pk)
        self.show_it_network_fields = bool(
            self.instance.pk and (
                self.instance.asset_type in it_network_types
                or self.instance.asset_category_id in self.it_network_category_ids
            )
        )
        endpoint = self.instance.endpoints.order_by("mezzo", "id").first() if self.instance.pk else None
        if endpoint:
            self.initial.setdefault("network_ip", endpoint.ip or "")
            self.initial.setdefault("network_switch_name", endpoint.switch_name or "")
            self.initial.setdefault("network_switch_port", endpoint.switch_port or "")
            self.initial.setdefault("network_patch_panel_port", endpoint.punto or "")
            self.initial.setdefault("network_mac", endpoint.mac or "")
        self.fields["asset_tag"].help_text = (
            "Lascia vuoto per assegnare il tag automaticamente in base alla categoria. "
            "Per i PC il formato è IT-000001."
        )
        self.fields["periodic_verification_ids"].queryset = PeriodicVerification.objects.order_by("name", "id")
        self.fields["periodic_verification_ids"].help_text = "Ogni asset puo appartenere a piu piani di manutenzione periodica."
        if self.instance and self.instance.pk:
            self.initial["periodic_verification_ids"] = list(
                self.instance.periodic_verifications.order_by("name", "id").values_list("id", flat=True)
            )
            selected_employee = ""
            if self.instance.assigned_legacy_user_id:
                for key, details in self.assignment_employee_details.items():
                    if str(details.get("legacy_user_id") or "") == str(self.instance.assigned_legacy_user_id):
                        selected_employee = key
                        break
            if selected_employee:
                self.initial.setdefault("assignment_employee_id", selected_employee)
            elif self.instance.assignment_reparto and self.instance.assignment_to.startswith("Reparto "):
                self.initial.setdefault("assignment_mode", ASSIGNMENT_MODE_DEPARTMENT)
                self.initial.setdefault("assignment_department_value", self.instance.assignment_reparto)

            # Migrazione "soft": se la data nativa è vuota ma esiste un valore storico
            # importato in extra_columns, pre-popola il campo così la modifica parte dal
            # valore già mostrato nel dettaglio invece che da vuoto.
            for native_field in ("purchase_date", "production_date"):
                if getattr(self.instance, native_field, None):
                    continue
                legacy_value = self._custom_date(self._original_extra_columns.get(native_field))
                if legacy_value:
                    self.initial.setdefault(native_field, legacy_value)

        for field_def in self.custom_fields:
            field_name = self._custom_field_form_name(field_def.code)
            initial_value = self._custom_value_from_extra(field_def)
            if field_def.field_type == AssetCustomField.TYPE_NUMBER:
                self.fields[field_name] = forms.DecimalField(
                    required=False,
                    label=field_def.label,
                    max_digits=16,
                    decimal_places=2,
                )
            elif field_def.field_type == AssetCustomField.TYPE_DATE:
                self.fields[field_name] = forms.DateField(
                    required=False,
                    label=field_def.label,
                    input_formats=["%Y-%m-%d", "%d/%m/%Y"],
                    widget=forms.DateInput(attrs={"type": "date"}),
                )
            elif field_def.field_type == AssetCustomField.TYPE_BOOL:
                self.fields[field_name] = forms.BooleanField(required=False, label=field_def.label)
            else:
                self.fields[field_name] = forms.CharField(required=False, label=field_def.label, max_length=500)
            self.initial[field_name] = initial_value
            self.dynamic_field_names.append(field_name)

        self.list_suggestions = list_suggestions
        for field_name in [
            "reparto",
            "manufacturer",
            "model",
            "assignment_to",
            "assignment_reparto",
            "assignment_location",
        ]:
            suggestions = list_suggestions.get(field_name, [])
            if field_name in self.fields and suggestions:
                self.fields[field_name].widget.attrs["list"] = f"list_{field_name}"


        self._setup_assignment_chooser_fields()

        _attach_input_css(self)
        if "assignment_mode" in self.fields:
            self.fields["assignment_mode"].widget.attrs["class"] = ""
        for field_name in ["include_in_plant_layout"]:
            if field_name in self.fields:
                self.fields[field_name].widget.attrs["class"] = ""

    def clean_network_mac(self):
        from .services.mac import normalizza_mac

        valore = (self.cleaned_data.get("network_mac") or "").strip()
        mac = normalizza_mac(valore)
        if valore and not mac:
            raise forms.ValidationError("MAC non valido: usa 12 cifre esadecimali, es. aa:bb:cc:dd:ee:ff.")
        return mac

    def clean(self):
        cleaned_data = super().clean()
        cleaned_data = self._validate_assignment_chooser(cleaned_data)
        selected_category = cleaned_data.get("asset_category")
        if selected_category and selected_category.base_asset_type == Asset.TYPE_WORK_MACHINE and not self.instance.pk:
            self.add_error("asset_category", "Per questa categoria usa il form Macchine di lavoro.")
        elif selected_category and selected_category.base_asset_type == Asset.TYPE_CHEMICAL:
            self.add_error("asset_category", "Per questa categoria usa Schede di sicurezza (o \"+ Nuovo prodotto chimico\").")
        e_it = (
            (selected_category is not None and selected_category.pk in self.it_network_category_ids)
            or (self.instance.pk and self.instance.asset_type in IT_DEVICE_TYPES)
        )
        _richiedi_reparto(self, cleaned_data, non_it=not e_it)
        return self._validate_category_fields(cleaned_data)


class AssetAssignmentForm(forms.ModelForm):
    assigned_user_id = forms.ChoiceField(required=False, label="Dipendente")

    class Meta:
        model = Asset
        fields = ["assignment_to", "assignment_reparto", "assignment_location", "notes"]
        labels = {
            "assignment_to": "Assegnato a",
            "assignment_reparto": "Reparto assegnazione",
            "assignment_location": "Posizione assegnazione",
            "notes": "Note assegnazione",
        }
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        user_choices = kwargs.pop("user_choices", None)
        selected_user_id = kwargs.pop("selected_user_id", None)
        list_suggestions = kwargs.pop("list_suggestions", None) or {}
        super().__init__(*args, **kwargs)
        choices = [("", "-- Nessun dipendente --")]
        if user_choices:
            choices.extend(user_choices)
        # L'elenco ha solo chi è in forza: l'assegnatario già salvato, se nel
        # frattempo è cessato, resta scelto (altrimenti il salvataggio fallirebbe).
        if selected_user_id and str(selected_user_id) not in {str(v) for v, _ in choices}:
            choices.append((str(selected_user_id), f"Utente #{selected_user_id} (non più in forza)"))
        self.fields["assigned_user_id"].choices = choices
        if selected_user_id is not None:
            self.initial["assigned_user_id"] = str(selected_user_id or "")

        self.list_suggestions = list_suggestions
        for field_name in ["assignment_to", "assignment_reparto", "assignment_location"]:
            suggestions = list_suggestions.get(field_name, [])
            if field_name in self.fields and suggestions:
                self.fields[field_name].widget.attrs["list"] = f"list_{field_name}"
        _attach_input_css(self)


ASSET_STATUS_ACTIVE = "ATTIVI"


class AssetFilterForm(forms.Form):
    q = forms.CharField(required=False, label="Ricerca")
    asset_type = forms.ChoiceField(
        required=False,
        label="Tipo",
        choices=[("", "Tutti i tipi"), *Asset.TYPE_CHOICES],
    )
    asset_category = forms.ModelChoiceField(
        required=False,
        label="Categoria",
        queryset=AssetCategory.objects.none(),
        empty_label="Tutte le categorie",
    )
    reparto = forms.CharField(required=False, label="Reparto")
    # Stato: lo usano anche i KPI cliccabili (cruscotto, impostazioni) per aprire
    # l'elenco con lo stesso insieme che contano. «Non dismessi» = tutto tranne RETIRED.
    status = forms.ChoiceField(
        required=False,
        label="Stato",
        choices=[("", "Tutti gli stati"), (ASSET_STATUS_ACTIVE, "Non dismessi"), *Asset.STATUS_CHOICES],
    )
    vlan = forms.IntegerField(required=False, label="VLAN", min_value=1)
    ip = forms.CharField(required=False, label="IP")
    # Filtri di produzione: rilevanti solo nel contesto "Asset produzione"
    # (?group=production), operano sul profilo WorkMachine collegato.
    cnc_only = forms.BooleanField(required=False, label="Solo CNC")
    five_axes_only = forms.BooleanField(required=False, label="Solo 5 assi")
    tcr_only = forms.BooleanField(required=False, label="Solo TCR")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        selected_category_id = self.data.get(self.add_prefix("asset_category")) or self.data.get("asset_category")
        category_filter = Q(is_active=True)
        if selected_category_id:
            category_filter |= Q(pk=selected_category_id)
        self.fields["asset_category"].queryset = AssetCategory.objects.filter(category_filter).order_by(
            "sort_order",
            "label",
            "id",
        )
        _attach_input_css(self)
        for field_name in ["cnc_only", "five_axes_only", "tcr_only"]:
            self.fields[field_name].widget.attrs["class"] = ""


class WorkMachineFilterForm(forms.Form):
    q = forms.CharField(required=False, label="Ricerca")
    reparto = forms.CharField(required=False, label="Reparto")
    status = forms.ChoiceField(
        required=False,
        label="Stato",
        choices=[("", "Tutti gli stati"), *Asset.STATUS_CHOICES],
    )
    cnc_only = forms.BooleanField(required=False, label="Solo CNC")
    five_axes_only = forms.BooleanField(required=False, label="Solo 5 assi")
    tcr_only = forms.BooleanField(required=False, label="Solo TCR")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _attach_input_css(self)
        for field_name in ["cnc_only", "five_axes_only", "tcr_only"]:
            self.fields[field_name].widget.attrs["class"] = ""


# Tipi che popolano la pagina "Dispositivi IT". TYPE_OTHER e' escluso di
# proposito: gli asset generici/di impianto (es. bruciatori) non sono IT e non
# devono comparire qui. Per l'hardware IT generico usare TYPE_HW ("Dispositivo").
IT_DEVICE_TYPES = _IT_DEVICE_TYPES

PRODUCTION_ASSET_TYPES = [
    Asset.TYPE_CNC,
    Asset.TYPE_WORK_MACHINE,
    Asset.TYPE_CARROPONTE,
]

# Complemento di IT_DEVICE_TYPES: tutto cio' che non e' un dispositivo IT.
# La manutenzione periodica deve poter coprire QUALSIASI asset, quindi lo scope
# "non IT" non puo' essere una whitelist di tre tipi (CNC/macchina/carroponte):
# lascerebbe fuori impianti generici (TYPE_OTHER), prodotti chimici e ogni tipo
# aggiunto in futuro. Derivandolo da TYPE_CHOICES la copertura resta totale.
NON_IT_ASSET_TYPES = [v for v, _label in Asset.TYPE_CHOICES if v not in IT_DEVICE_TYPES]

IT_DEVICE_TYPE_CHOICES = [
    (v, label) for v, label in Asset.TYPE_CHOICES
    if v in IT_DEVICE_TYPES
]


class DeviceFilterForm(forms.Form):
    q = forms.CharField(required=False, label="Ricerca")
    asset_type = forms.ChoiceField(
        required=False,
        label="Tipo",
        choices=[("", "Tutti i tipi"), *IT_DEVICE_TYPE_CHOICES],
    )
    status = forms.ChoiceField(
        required=False,
        label="Stato",
        choices=[("", "Tutti gli stati"), *Asset.STATUS_CHOICES],
    )
    reparto = forms.CharField(required=False, label="Reparto")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _attach_input_css(self)


class AssetComponentForm(forms.ModelForm):
    class Meta:
        model = AssetComponent
        fields = [
            "asset",
            "code",
            "name",
            "component_type",
            "serial_number",
            "manufacturer",
            "model",
            "installed_on",
            "notes",
            "is_active",
        ]
        labels = {
            "asset": "Asset",
            "code": "Codice componente",
            "name": "Nome componente",
            "component_type": "Tipo componente",
            "serial_number": "Numero seriale",
            "manufacturer": "Produttore",
            "model": "Modello",
            "installed_on": "Installato il",
            "notes": "Note",
            "is_active": "Attivo",
        }
        widgets = {
            "installed_on": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        locked_asset = kwargs.pop("locked_asset", None)
        asset_queryset = kwargs.pop("asset_queryset", None)
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk and locked_asset is None:
            locked_asset = self.instance.asset
        self.locked_asset = locked_asset
        self.fields["asset"].queryset = asset_queryset or Asset.objects.order_by("name", "asset_tag", "id")
        self.fields["asset"].help_text = "Asset proprietario del componente."
        if self.locked_asset is not None:
            self.fields["asset"].queryset = Asset.objects.filter(pk=self.locked_asset.pk)
            self.fields["asset"].required = False
            self.initial["asset"] = self.locked_asset.pk
            self.fields["asset"].widget = forms.HiddenInput()
        _attach_input_css(self)
        if isinstance(self.fields["asset"].widget, forms.HiddenInput):
            self.fields["asset"].widget.attrs.pop("class", None)

    def clean_code(self):
        return (self.cleaned_data.get("code") or "").strip()

    def clean_name(self):
        return (self.cleaned_data.get("name") or "").strip()

    def clean_component_type(self):
        return (self.cleaned_data.get("component_type") or "").strip()

    def clean_serial_number(self):
        return (self.cleaned_data.get("serial_number") or "").strip()

    def clean_manufacturer(self):
        return (self.cleaned_data.get("manufacturer") or "").strip()

    def clean_model(self):
        return (self.cleaned_data.get("model") or "").strip()

    def clean_notes(self):
        return (self.cleaned_data.get("notes") or "").strip()

    def clean(self):
        cleaned_data = super().clean()
        asset = self.locked_asset or cleaned_data.get("asset")
        code = (cleaned_data.get("code") or "").strip()
        if self.locked_asset is not None:
            cleaned_data["asset"] = self.locked_asset
        if asset and code:
            duplicate_qs = AssetComponent.objects.filter(asset=asset, code__iexact=code)
            if self.instance.pk:
                duplicate_qs = duplicate_qs.exclude(pk=self.instance.pk)
            if duplicate_qs.exists():
                self.add_error("code", "Esiste gia un componente con questo codice per l'asset selezionato.")
        return cleaned_data


class AssetAdministrativeDeadlineForm(forms.ModelForm):
    class Meta:
        model = AssetAdministrativeDeadline
        fields = [
            "asset",
            "component",
            "deadline_type",
            "title",
            "reference_code",
            "issuer",
            "fornitore",
            "issued_on",
            "due_date",
            "recurrence_months",
            "warning_days",
            "notes",
            "is_active",
        ]
        labels = {
            "asset": "Asset",
            "component": "Componente",
            "deadline_type": "Tipo scadenza",
            "title": "Titolo",
            "reference_code": "Riferimento",
            "issuer": "Ente / Emittente",
            "fornitore": "Ditta che se ne occupa",
            "issued_on": "Data emissione",
            "due_date": "Data scadenza",
            "warning_days": "Preavviso (giorni)",
            "recurrence_months": "Si ripete ogni (mesi)",
            "notes": "Note",
            "is_active": "Attiva",
        }
        widgets = {
            "issued_on": forms.DateInput(attrs={"type": "date"}),
            "due_date": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        locked_asset = kwargs.pop("locked_asset", None)
        asset_queryset = kwargs.pop("asset_queryset", None)
        preselected_component = kwargs.pop("preselected_component", None)
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk and locked_asset is None:
            locked_asset = self.instance.asset
        self.locked_asset = locked_asset
        self.preselected_component = preselected_component

        self.fields["asset"].queryset = asset_queryset or Asset.objects.order_by("name", "asset_tag", "id")
        self.fields["asset"].help_text = "L'asset a cui appartiene la scadenza."
        self.fields["component"].required = False
        self.fields["component"].help_text = "Opzionale: collega la scadenza a un componente dello stesso asset."
        self.fields["warning_days"].help_text = "Numero di giorni usato per evidenziare le scadenze imminenti."
        from anagrafica.models import Fornitore

        attuale = getattr(self.instance, "fornitore_id", None)
        self.fields["fornitore"].queryset = Fornitore.objects.filter(Q(is_active=True) | Q(pk=attuale or 0)).order_by("ragione_sociale")
        self.fields["fornitore"].required = False
        self.fields["fornitore"].help_text = "Opzionale: la ditta che fa il rinnovo o la verifica. La scadenza compare nella sua scheda fornitore."
        self.fields["recurrence_months"].help_text = (
            "Es. 12 = annuale, 24 = biennale. Vuoto = scadenza unica. Con la periodicita' basta una sola voce: "
            "«Registra» la rinnova da sola, dalla scadenza teorica (31/12 resta 31/12 anche se fatta prima o dopo)."
        )

        selected_asset_id = None
        selected_component_id = None
        if self.locked_asset is not None:
            selected_asset_id = self.locked_asset.pk
            self.fields["asset"].queryset = Asset.objects.filter(pk=self.locked_asset.pk)
            self.fields["asset"].required = False
            self.initial["asset"] = self.locked_asset.pk
            self.fields["asset"].widget = forms.HiddenInput()
        elif self.is_bound:
            selected_asset_id = self.data.get(self.add_prefix("asset")) or self.data.get("asset")
        elif self.instance and self.instance.pk:
            selected_asset_id = self.instance.asset_id
        else:
            selected_asset_id = self.initial.get("asset") or getattr(preselected_component, "asset_id", None)

        if self.is_bound:
            selected_component_id = self.data.get(self.add_prefix("component")) or self.data.get("component")
        elif self.instance and self.instance.pk:
            selected_component_id = self.instance.component_id
        elif preselected_component is not None:
            selected_component_id = preselected_component.pk

        component_qs = AssetComponent.objects.none()
        if selected_asset_id:
            component_filter = Q(asset_id=selected_asset_id)
            if selected_component_id:
                component_filter |= Q(pk=selected_component_id)
            component_qs = AssetComponent.objects.filter(component_filter).order_by("-is_active", "name", "code", "id")
        elif selected_component_id:
            component_qs = AssetComponent.objects.filter(pk=selected_component_id).order_by("-is_active", "name", "code", "id")
        self.fields["component"].queryset = component_qs

        if preselected_component is not None and not self.is_bound and not self.instance.pk:
            self.initial.setdefault("component", preselected_component.pk)
            self.initial.setdefault("asset", preselected_component.asset_id)

        _attach_input_css(self)
        if isinstance(self.fields["asset"].widget, forms.HiddenInput):
            self.fields["asset"].widget.attrs.pop("class", None)

    def clean_title(self):
        return (self.cleaned_data.get("title") or "").strip()

    def clean_reference_code(self):
        return (self.cleaned_data.get("reference_code") or "").strip()

    def clean_issuer(self):
        return (self.cleaned_data.get("issuer") or "").strip()

    def clean_notes(self):
        return (self.cleaned_data.get("notes") or "").strip()

    def clean_warning_days(self):
        value = self.cleaned_data.get("warning_days")
        if value in (None, ""):
            return 30
        return int(value)

    def clean(self):
        cleaned_data = super().clean()
        asset = self.locked_asset or cleaned_data.get("asset")
        component = cleaned_data.get("component")
        if self.locked_asset is not None:
            cleaned_data["asset"] = self.locked_asset
        if asset is not None and component is not None and component.asset_id != asset.id:
            self.add_error("component", "Il componente selezionato non appartiene all'asset indicato.")
        if cleaned_data.get("fornitore") and not cleaned_data.get("issuer"):
            cleaned_data["issuer"] = cleaned_data["fornitore"].ragione_sociale[:200]
        return cleaned_data


class MaintenanceInterventionTemplateForm(forms.ModelForm):
    class Meta:
        model = MaintenanceInterventionTemplate
        fields = [
            "code",
            "label",
            "maintenance_type",
            "description",
            "estimated_duration_minutes",
            "required_materials",
            "asset_category",
            "sort_order",
            "is_active",
        ]
        labels = {
            "code": "Codice",
            "label": "Nome attivita",
            "maintenance_type": "Famiglia",
            "description": "Istruzioni operative",
            "estimated_duration_minutes": "Durata prevista (minuti)",
            "required_materials": "Materiali e attrezzature",
            "asset_category": "Categoria asset",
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
        current_category_id = getattr(self.instance, "asset_category_id", None)
        category_qs = AssetCategory.objects.filter(Q(is_active=True) | Q(pk=current_category_id)).order_by(
            "sort_order",
            "label",
            "id",
        )
        self.fields["asset_category"].required = False
        self.fields["asset_category"].queryset = category_qs
        self.fields["asset_category"].help_text = "Lascia vuoto per un template generale riutilizzabile su piu categorie."
        self.fields["description"].help_text = "Cosa deve essere fatto e quale risultato e atteso."
        self.fields["estimated_duration_minutes"].help_text = "Valore indicativo per organizzare il carico del team."
        self.fields["required_materials"].help_text = "Un elemento per riga, se utile."
        self.fields["maintenance_type"].required = False
        self.fields["maintenance_type"].initial = (
            self.fields["maintenance_type"].initial or MaintenanceInterventionTemplate.TYPE_ROUTINE
        )
        self.fields["estimated_duration_minutes"].required = False
        _attach_input_css(self)

    def clean_code(self):
        return (self.cleaned_data.get("code") or "").strip()

    def clean_label(self):
        return (self.cleaned_data.get("label") or "").strip()

    def clean_description(self):
        return (self.cleaned_data.get("description") or "").strip()

    def clean_maintenance_type(self):
        return self.cleaned_data.get("maintenance_type") or MaintenanceInterventionTemplate.TYPE_ROUTINE

    def clean_estimated_duration_minutes(self):
        return int(self.cleaned_data.get("estimated_duration_minutes") or 0)

    def clean_required_materials(self):
        return (self.cleaned_data.get("required_materials") or "").strip()


class MaintenanceChecklistStepForm(forms.ModelForm):
    class Meta:
        model = MaintenanceChecklistStep
        fields = ["step_number", "description", "step_type", "is_mandatory", "unit", "range_min", "range_max"]
        labels = {
            "step_number": "N.",
            "description": "Step checklist",
            "step_type": "Tipo",
            "is_mandatory": "Obbligatorio",
            "unit": "Unità",
            "range_min": "Min",
            "range_max": "Max",
        }
        widgets = {
            "description": forms.TextInput(attrs={"placeholder": "Es. Verifica livello olio e perdite"}),
            "step_number": forms.NumberInput(attrs={"min": 0, "step": 10}),
            "unit": forms.TextInput(attrs={"placeholder": "°C, bar..."}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Il numero step è opzionale: se vuoto viene auto-assegnato in fase di salvataggio.
        self.fields["step_number"].required = False
        self.fields["step_type"].required = False
        self.fields["unit"].required = False
        self.fields["range_min"].required = False
        self.fields["range_max"].required = False
        self.fields["is_mandatory"].required = False
        _attach_input_css(self)

    def clean_description(self):
        return (self.cleaned_data.get("description") or "").strip()

    def clean_step_type(self):
        return self.cleaned_data.get("step_type") or MaintenanceChecklistStep._meta.get_field("step_type").default


# Formset inline: gli step di checklist appartengono a un MaintenanceInterventionTemplate
# e vengono copiati negli OdL alla creazione (vedi copy_template_checklist_to_workorder).
MaintenanceChecklistStepFormSet = forms.inlineformset_factory(
    MaintenanceInterventionTemplate,
    MaintenanceChecklistStep,
    form=MaintenanceChecklistStepForm,
    extra=2,
    can_delete=True,
)


class MaintenanceRuleForm(forms.ModelForm):
    class Meta:
        model = MaintenanceRule
        fields = [
            "intervention_template",
            "asset_category",
            "scope_type",
            "assets",
            "threshold_type",
            "threshold_value",
            "warning_days",
            "first_due_date",
            "execution_mode",
            "supplier",
            "assigned_to",
            "auto_generate_workorders",
            "sort_order",
            "is_active",
            "notes",
        ]
        labels = {
            "intervention_template": "Tipo di attivita",
            "asset_category": "Categoria asset",
            "scope_type": "Asset coinvolti",
            "assets": "Seleziona gli asset",
            "threshold_type": "Tipo soglia",
            "threshold_value": "Frequenza",
            "warning_days": "Preavviso (giorni)",
            "first_due_date": "Prima scadenza",
            "execution_mode": "Esecuzione",
            "supplier": "Ditta esterna (se esterna)",
            "assigned_to": "Manutentore responsabile",
            "auto_generate_workorders": "Genera automaticamente gli interventi",
            "sort_order": "Ordine",
            "is_active": "Attiva",
            "notes": "Note",
        }
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 4}),
            "first_due_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "assets": forms.CheckboxSelectMultiple(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Le soglie a contatore (ore/km/cicli) escono dal flusso manutentivo: senza
        # letture attendibili producevano scadenze false presentate come verdi. Non si
        # possono piu' creare; le regole esistenti restano leggibili finche' il vecchio
        # motore non viene ritirato del tutto.
        self.fields["threshold_type"].choices = [
            (value, label)
            for value, label in MaintenanceRule.THRESHOLD_TYPE_CHOICES
            if value == MaintenanceRule.THRESHOLD_DAYS
        ]
        current_category_id = getattr(self.instance, "asset_category_id", None)
        selected_category_id = None
        if self.is_bound:
            selected_category_id = self.data.get(self.add_prefix("asset_category")) or self.data.get("asset_category")
        elif current_category_id:
            selected_category_id = current_category_id
        else:
            selected_category_id = self.initial.get("asset_category")

        current_template_id = getattr(self.instance, "intervention_template_id", None)

        category_qs = AssetCategory.objects.filter(Q(is_active=True) | Q(pk=current_category_id)).order_by(
            "sort_order",
            "label",
            "id",
        )
        template_filter = Q(is_active=True)
        if selected_category_id:
            template_filter &= Q(asset_category__isnull=True) | Q(asset_category_id=selected_category_id)
        if current_template_id:
            template_filter |= Q(pk=current_template_id)
        template_qs = MaintenanceInterventionTemplate.objects.filter(template_filter).order_by(
            "sort_order",
            "label",
            "id",
        )

        self.fields["asset_category"].queryset = category_qs
        self.fields["intervention_template"].queryset = template_qs
        current_asset_ids = list(self.instance.assets.values_list("pk", flat=True)) if self.instance.pk else []
        asset_qs = Asset.objects.filter(
            Q(status=Asset.STATUS_IN_USE) | Q(pk__in=current_asset_ids)
        ).select_related("asset_category")
        self.fields["assets"].queryset = asset_qs.order_by("name", "asset_tag", "id")
        self.fields["assets"].required = False
        self.fields["assets"].help_text = "Usato solo con 'Solo asset selezionati'."
        self.asset_scope_groups = self._build_asset_scope_groups()
        from django.contrib.auth import get_user_model

        User = get_user_model()
        current_assigned_id = getattr(self.instance, "assigned_to_id", None)
        self.fields["assigned_to"].queryset = (
            _utenti_in_forza(User.objects.all()) | User.objects.filter(pk=current_assigned_id)
        ).order_by("first_name", "last_name", "username")
        self.fields["assigned_to"].label_from_instance = user_display_label
        self.fields["assigned_to"].required = False
        self.fields["scope_type"].required = False
        self.fields["scope_type"].initial = self.fields["scope_type"].initial or MaintenanceRule.SCOPE_CATEGORY
        self.fields["warning_days"].required = False
        self.fields["intervention_template"].help_text = (
            "Sono disponibili i template generali e quelli della categoria selezionata."
        )
        self.fields["threshold_value"].help_text = (
            "Giorni: dalla data dell'ultima esecuzione. Ore/km/cicli: valutati sul contatore "
            "(AssetMeter) dell'asset; serve un contatore del tipo corrispondente."
        )
        self.fields["warning_days"].help_text = "Giorni di preallerta prima della scadenza operativa."
        self.fields["first_due_date"].required = False
        self.fields["first_due_date"].help_text = "Se vuota, un piano mai eseguito risulta subito da pianificare."
        self.fields["auto_generate_workorders"].required = False
        self.fields["auto_generate_workorders"].help_text = (
            "Se disattivato, il piano resta nello scadenzario ma l'intervento viene aperto manualmente."
        )
        self.fields["notes"].help_text = "Note operative o eccezioni della policy standard."
        # Interna/esterna: default INTERNA se non specificato (backward-compatible con i
        # POST/import che non inviano il campo). Fornitore sempre opzionale.
        self.fields["execution_mode"].required = False
        self.fields["execution_mode"].initial = (
            self.fields["execution_mode"].initial or MaintenanceRule.MODE_INTERNAL
        )
        self.fields["supplier"].required = False
        self.fields["supplier"].help_text = (
            "Solo per manutenzioni esterne; lascia vuoto se interna o se la ditta non è ancora definita."
        )
        _attach_input_css(self)

    def _build_asset_scope_groups(self):
        """Raggruppa gli asset selezionabili come 'scope' della regola per reparto, con badge
        quando esiste già un override attivo (solo in edit: una regola nuova non ha override).
        Usato dal template al posto del rendering automatico di CheckboxSelectMultiple, per
        poter raggruppare e mostrare il badge senza toccare la validazione del campo."""
        selected_ids = {str(getattr(v, "pk", v)) for v in (self["assets"].value() or [])}

        override_by_asset_id = {}
        if self.instance.pk:
            overrides = MaintenanceRuleAssetOverride.objects.filter(base_rule_id=self.instance.pk)
            for override in overrides:
                if override.is_disabled:
                    override_by_asset_id[override.asset_id] = {"label": "Disabilitata", "css_class": "muted"}
                elif override.has_effective_override:
                    override_by_asset_id[override.asset_id] = {"label": "Personalizzata", "css_class": "warn"}

        groups: dict[str, list[dict]] = {}
        for asset in self.fields["assets"].queryset:
            reparto = (asset.reparto or "").strip() or "Senza reparto"
            groups.setdefault(reparto, []).append(
                {
                    "id": asset.pk,
                    "label": str(asset),
                    "checked": str(asset.pk) in selected_ids,
                    "override": override_by_asset_id.get(asset.pk),
                }
            )
        return [
            {"reparto": reparto, "items": items}
            for reparto, items in sorted(groups.items(), key=lambda kv: (kv[0] == "Senza reparto", kv[0]))
        ]

    def clean_notes(self):
        return (self.cleaned_data.get("notes") or "").strip()

    def clean_execution_mode(self):
        return self.cleaned_data.get("execution_mode") or MaintenanceRule.MODE_INTERNAL

    def clean_scope_type(self):
        return self.cleaned_data.get("scope_type") or MaintenanceRule.SCOPE_CATEGORY

    def clean_warning_days(self):
        value = self.cleaned_data.get("warning_days")
        if value in (None, ""):
            return 15
        return int(value)

    def clean(self):
        cleaned_data = super().clean()
        category = cleaned_data.get("asset_category")
        template = cleaned_data.get("intervention_template")
        if category is not None and template is not None:
            if template.asset_category_id and template.asset_category_id != category.id:
                self.add_error(
                    "intervention_template",
                    "Il template selezionato appartiene a una categoria diversa dalla regola.",
                )
        scope_type = cleaned_data.get("scope_type") or MaintenanceRule.SCOPE_CATEGORY
        assets = cleaned_data.get("assets")
        if scope_type == MaintenanceRule.SCOPE_ASSETS:
            if not assets:
                self.add_error("assets", "Seleziona almeno un asset per questo piano.")
            elif category is not None and any(asset.asset_category_id != category.id for asset in assets):
                self.add_error("assets", "Tutti gli asset selezionati devono appartenere alla categoria scelta.")
        else:
            cleaned_data["assets"] = self.fields["assets"].queryset.none()
        return cleaned_data


class MaintenanceRuleAssetOverrideForm(forms.ModelForm):
    class Meta:
        model = MaintenanceRuleAssetOverride
        fields = [
            "asset",
            "base_rule",
            "override_threshold_type",
            "override_threshold_value",
            "override_intervention_template",
            "is_disabled",
            "notes",
        ]
        labels = {
            "asset": "Asset",
            "base_rule": "Regola base",
            "override_threshold_type": "Tipo soglia override",
            "override_threshold_value": "Valore soglia override",
            "override_intervention_template": "Template intervento override",
            "is_disabled": "Disabilita per questo asset",
            "notes": "Note override",
        }
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        locked_asset = kwargs.pop("locked_asset", None)
        locked_base_rule = kwargs.pop("locked_base_rule", None)
        super().__init__(*args, **kwargs)

        if self.instance and self.instance.pk and locked_asset is None:
            locked_asset = self.instance.asset
        if self.instance and self.instance.pk and locked_base_rule is None:
            locked_base_rule = self.instance.base_rule

        self.locked_asset = locked_asset
        self.locked_base_rule = locked_base_rule

        current_asset_id = getattr(self.instance, "asset_id", None)
        current_rule_id = getattr(self.instance, "base_rule_id", None)
        current_template_id = getattr(self.instance, "override_intervention_template_id", None)

        selected_asset_id = None
        if locked_asset is not None:
            selected_asset_id = locked_asset.id
        elif self.is_bound:
            selected_asset_id = self.data.get(self.add_prefix("asset")) or self.data.get("asset")
        elif current_asset_id:
            selected_asset_id = current_asset_id
        else:
            selected_asset_id = self.initial.get("asset")

        selected_rule_id = None
        if locked_base_rule is not None:
            selected_rule_id = locked_base_rule.id
        elif self.is_bound:
            selected_rule_id = self.data.get(self.add_prefix("base_rule")) or self.data.get("base_rule")
        elif current_rule_id:
            selected_rule_id = current_rule_id
        else:
            selected_rule_id = self.initial.get("base_rule")

        asset_qs = Asset.objects.select_related("asset_category").order_by("name", "asset_tag", "id")
        if current_asset_id:
            asset_qs = asset_qs.filter(Q(pk=current_asset_id) | Q(asset_category__isnull=False))
        self.fields["asset"].queryset = asset_qs

        if locked_asset is not None:
            self.fields["asset"].queryset = Asset.objects.filter(pk=locked_asset.pk)
            self.fields["asset"].required = False
            self.initial["asset"] = locked_asset.pk
            self.fields["asset"].widget = forms.HiddenInput()

        rule_qs = MaintenanceRule.objects.select_related("asset_category", "intervention_template").order_by(
            "asset_category__sort_order",
            "asset_category__label",
            "sort_order",
            "id",
        )
        if selected_asset_id:
            asset_for_rules = Asset.objects.filter(pk=selected_asset_id).only("asset_category_id").first()
            if asset_for_rules and asset_for_rules.asset_category_id:
                rule_qs = rule_qs.filter(asset_category_id=asset_for_rules.asset_category_id)
            elif locked_base_rule is None and current_rule_id is None:
                rule_qs = rule_qs.none()
        if current_rule_id:
            rule_qs = MaintenanceRule.objects.select_related("asset_category", "intervention_template").filter(
                Q(pk=current_rule_id) | Q(pk__in=rule_qs.values("pk"))
            )
        self.fields["base_rule"].queryset = rule_qs

        if locked_base_rule is not None:
            self.fields["base_rule"].queryset = MaintenanceRule.objects.filter(pk=locked_base_rule.pk)
            self.fields["base_rule"].required = False
            self.initial["base_rule"] = locked_base_rule.pk
            self.fields["base_rule"].widget = forms.HiddenInput()

        template_qs = MaintenanceInterventionTemplate.objects.order_by("sort_order", "label", "id")
        category_id = None
        if locked_base_rule is not None:
            category_id = locked_base_rule.asset_category_id
        elif selected_rule_id:
            base_rule = MaintenanceRule.objects.filter(pk=selected_rule_id).only("asset_category_id").first()
            category_id = getattr(base_rule, "asset_category_id", None)
        if category_id:
            template_qs = template_qs.filter(Q(is_active=True), Q(asset_category__isnull=True) | Q(asset_category_id=category_id))
        else:
            template_qs = template_qs.filter(is_active=True, asset_category__isnull=True)
        if current_template_id:
            template_qs = MaintenanceInterventionTemplate.objects.filter(Q(pk=current_template_id) | Q(pk__in=template_qs.values("pk")))
        self.fields["override_intervention_template"].required = False
        self.fields["override_intervention_template"].queryset = template_qs.order_by("sort_order", "label", "id")

        self.fields["override_threshold_type"].required = False
        self.fields["override_threshold_type"].choices = [
            choice
            for choice in self.fields["override_threshold_type"].choices
            if choice[0] in ("", None, MaintenanceRule.THRESHOLD_DAYS)
        ]
        self.fields["override_threshold_value"].required = False
        self.fields["asset"].help_text = "Asset su cui applicare la personalizzazione."
        self.fields["base_rule"].help_text = "Regola standard ereditata dalla categoria dell'asset."
        self.fields["override_threshold_type"].help_text = (
            "Lascia vuoto per mantenere il tipo soglia standard; se lo cambi, indica anche il nuovo valore."
        )
        self.fields["override_threshold_value"].help_text = "Lascia vuoto per mantenere il valore soglia standard."
        self.fields["override_intervention_template"].help_text = (
            "Disponibili template generali o della stessa categoria della regola base."
        )
        self.fields["notes"].help_text = "Note specifiche dell'override per questo asset."
        _attach_input_css(self)
        for field_name in ("asset", "base_rule"):
            if isinstance(self.fields[field_name].widget, forms.HiddenInput):
                self.fields[field_name].widget.attrs.pop("class", None)

    def clean_notes(self):
        return (self.cleaned_data.get("notes") or "").strip()

    def clean(self):
        cleaned_data = super().clean()
        asset = self.locked_asset or cleaned_data.get("asset")
        base_rule = self.locked_base_rule or cleaned_data.get("base_rule")
        override_type = cleaned_data.get("override_threshold_type")
        override_value = cleaned_data.get("override_threshold_value")
        override_template = cleaned_data.get("override_intervention_template")

        if self.locked_asset is not None:
            cleaned_data["asset"] = self.locked_asset
        if self.locked_base_rule is not None:
            cleaned_data["base_rule"] = self.locked_base_rule

        if asset is not None and base_rule is not None:
            asset_category_id = getattr(asset, "asset_category_id", None)
            if not asset_category_id or asset_category_id != base_rule.asset_category_id:
                self.add_error("base_rule", "La regola selezionata non appartiene alla categoria dell'asset.")

        if override_type and override_value in (None, ""):
            self.add_error(
                "override_threshold_value",
                "Quando imposti un tipo soglia override devi indicare anche il valore soglia override.",
            )

        if override_template is not None and base_rule is not None:
            if override_template.asset_category_id and override_template.asset_category_id != base_rule.asset_category_id:
                self.add_error(
                    "override_intervention_template",
                    "Il template override deve essere generale oppure della stessa categoria della regola base.",
                )

        return cleaned_data


class ChemicalAssetForm(forms.ModelForm):
    """Form dedicato all'asset di tipo "Prodotto chimico".

    Doppio comportamento: si aggancia un ``ProdottoChimico`` esistente (fonte unica
    in schede_sicurezza) oppure se ne crea uno nuovo inline. I dati chimici/SDS
    restano in schede_sicurezza; qui si porta l'identità asset + il link 1:1.

    Il ramo "nuovo prodotto" non ridichiara i campi chimici: monta
    ``ProdottoChimicoForm`` con prefisso ``pc-``, cosi' i due ingressi (questo e
    la schermata di schede_sicurezza) chiedono esattamente gli stessi dati,
    pittogrammi CLP compresi.
    """

    PRODOTTO_PREFIX = "pc"

    prodotto_mode = forms.ChoiceField(
        choices=[("existing", "Prodotto esistente"), ("new", "Nuovo prodotto")],
        initial="existing",
        label="Prodotto chimico",
    )
    prodotto_chimico = forms.ModelChoiceField(
        queryset=ProdottoChimico.objects.none(),
        required=False,
        label="Seleziona prodotto",
    )

    class Meta:
        model = Asset
        fields = ["asset_tag", "name", "status", "purchase_date", "notes"]
        labels = {
            "asset_tag": "Tag bene",
            "name": "Nome asset",
            "status": "Stato",
            "purchase_date": "Data acquisto",
            "notes": "Note",
        }
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 3}),
            "purchase_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["asset_tag"].required = False
        self.fields["prodotto_chimico"].queryset = ProdottoChimico.objects.filter(
            attivo=True
        ).order_by("nome")
        # Sotto-form condiviso con schede_sicurezza: bound solo se lo e' questo.
        self.prodotto_form = ProdottoChimicoForm(
            self.data if self.is_bound else None,
            prefix=self.PRODOTTO_PREFIX,
        )

    def clean_asset_tag(self):
        return (self.cleaned_data.get("asset_tag") or "").strip()

    def clean(self):
        cleaned = super().clean()
        mode = cleaned.get("prodotto_mode")
        if mode == "existing":
            prodotto = cleaned.get("prodotto_chimico")
            if not prodotto:
                self.add_error("prodotto_chimico", "Seleziona un prodotto chimico.")
            else:
                linked = getattr(prodotto, "asset_container", None)
                if linked and linked.pk != self.instance.pk:
                    self.add_error(
                        "prodotto_chimico",
                        "Questo prodotto è già collegato a un altro asset.",
                    )
        elif mode == "new":
            # Gli errori di dettaglio restano sui campi del sotto-form, che il
            # template rende accanto a ciascun campo.
            if not self.prodotto_form.is_valid():
                self.add_error(None, "Completa i dati del nuovo prodotto chimico.")
        return cleaned

    def save(self, commit=True):
        asset = super().save(commit=False)
        asset.asset_type = Asset.TYPE_CHEMICAL
        if not asset.asset_category_id:
            default_category = Asset.default_chemical_category()
            if default_category:
                asset.asset_category = default_category
        mode = self.cleaned_data.get("prodotto_mode")
        if mode == "new":
            prodotto = self.prodotto_form.save()
            asset.prodotto_chimico = prodotto
        else:
            prodotto = self.cleaned_data.get("prodotto_chimico")
            asset.prodotto_chimico = prodotto
        # Il reparto logistico dell'asset resta indipendente: la SDS e' ora
        # assegnata alle mansioni di rischio e non puo' derivare un reparto.
        if commit:
            asset.save()
        return asset


class WorkMachineAssetForm(AssetAssignmentChooserMixin, AssetCategoryFieldMixin, forms.ModelForm):
    asset_tag = forms.CharField(required=False, label="Tag bene")
    x_mm = forms.IntegerField(required=False, min_value=0, label="Corsa X (mm)")
    y_mm = forms.IntegerField(required=False, min_value=0, label="Corsa Y (mm)")
    z_mm = forms.IntegerField(required=False, min_value=0, label="Corsa Z (mm)")
    diameter_mm = forms.IntegerField(required=False, min_value=0, label="Diametro (mm)")
    spindle_mm = forms.IntegerField(required=False, min_value=0, label="Mandrino (mm)")
    year = forms.IntegerField(required=False, min_value=1900, max_value=9999, label="Anno macchina")
    tmc = forms.IntegerField(required=False, min_value=0, label="TMC")
    tcr_enabled = forms.BooleanField(required=False, label="TCR attivo")
    pressure_bar = forms.DecimalField(required=False, min_value=0, max_digits=8, decimal_places=2, label="Pressione (bar)")
    cnc_controlled = forms.BooleanField(required=False, label="Controllo CNC")
    five_axes = forms.BooleanField(required=False, label="5 assi")
    accuracy_from = forms.CharField(required=False, max_length=120, label="Accuracy from")
    next_maintenance_date = forms.DateField(
        required=False,
        label="Prossima manutenzione",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    maintenance_reminder_days = forms.IntegerField(required=False, min_value=0, label="Soglia reminder (giorni)")
    documents_specs_payload = forms.CharField(required=False, widget=forms.HiddenInput())
    documents_manuals_payload = forms.CharField(required=False, widget=forms.HiddenInput())
    documents_interventions_payload = forms.CharField(required=False, widget=forms.HiddenInput())
    periodic_verification_ids = forms.ModelMultipleChoiceField(
        required=False,
        queryset=PeriodicVerification.objects.none(),
        label="Manutenzione periodica",
        widget=forms.SelectMultiple(attrs={"size": 6}),
    )

    class Meta:
        model = Asset
        fields = [
            "asset_tag",
            "internal_number",
            "name",
            "acronimo",
            "asset_category",
            "reparto",
            "manufacturer",
            "model",
            "serial_number",
            "status",
            "purchase_date",
            "production_date",
            "assignment_to",
            "assignment_reparto",
            "assignment_location",
            "notes",
            "part_145",
        ]
        labels = {
            "internal_number": "Numero interno",
            "acronimo": "Acronimo",
            "name": "Nome macchina",
            "asset_category": "Categoria macchina",
            "reparto": "Reparto",
            "manufacturer": "Produttore",
            "model": "Modello",
            "serial_number": "Numero seriale",
            "status": "Stato",
            "purchase_date": "Data acquisto",
            "production_date": "Data fabbricazione",
            "assignment_to": "Responsabile",
            "assignment_reparto": "Reparto assegnazione",
            "assignment_location": "Posizione",
            "notes": "Note",
            "part_145": "Rientra in PART 145",
        }
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 4}),
            "purchase_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "production_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    asset_field_names = [
        "asset_tag",
        "internal_number",
        "name",
        "acronimo",
        "asset_category",
        "reparto",
        "manufacturer",
        "model",
        "serial_number",
        "status",
        "production_date",
        "purchase_date",
    ]
    layout_field_names = [
        "include_in_plant_layout",
    ]
    machine_field_names = [
        "x_mm",
        "y_mm",
        "z_mm",
        "diameter_mm",
        "spindle_mm",
        "year",
        "tmc",
        "pressure_bar",
        "accuracy_from",
        "next_maintenance_date",
        "maintenance_reminder_days",
        "tcr_enabled",
        "cnc_controlled",
        "five_axes",
    ]
    assignment_field_names = [
        "assignment_mode",
        "assignment_employee_id",
        "assignment_department_value",
        "assignment_to",
        "assignment_reparto",
        "assignment_location",
        "notes",
    ]
    verification_field_names = [
        "periodic_verification_ids",
    ]
    document_field_names = [
        "documents_specs_payload",
        "documents_manuals_payload",
        "documents_interventions_payload",
    ]
    document_field_map = {
        "documents_specs_payload": ("SPECIFICHE", "Specifiche"),
        "documents_manuals_payload": ("MANUALI", "Manuali"),
        "documents_interventions_payload": ("INTERVENTI", "Interventi"),
    }

    def clean_asset_tag(self):
        return (self.cleaned_data.get("asset_tag") or "").strip()

    def _ensure_manual_source_key(self) -> str:
        if self.instance and self.instance.pk:
            related = getattr(self.instance, "work_machine", None)
            source_key = (self.instance.source_key or getattr(related, "source_key", "")).strip()
            if source_key:
                return source_key
        return f"manual-wm-{uuid4().hex[:24]}"

    def _documents_from_extra(self, category: str) -> str:
        raw_docs = self._original_extra_columns.get("documents")
        if not isinstance(raw_docs, list):
            return "[]"
        rows = []
        for row in raw_docs:
            if not isinstance(row, dict):
                continue
            if (row.get("category") or "SPECIFICHE").upper() != category:
                continue
            rows.append(
                {
                    "name": str(row.get("name") or row.get("filename") or "").strip(),
                    "url": str(row.get("url") or "").strip(),
                    "date": str(row.get("date") or "").strip(),
                    "size": str(row.get("size") or "").strip(),
                }
            )
        return json.dumps(rows, ensure_ascii=False)

    def _parse_document_payload(self, value, category: str) -> list[dict[str, str]]:
        if not value:
            return []
        try:
            payload = json.loads(value)
        except (TypeError, ValueError, json.JSONDecodeError):
            raise forms.ValidationError("Formato documenti non valido.")
        if not isinstance(payload, list):
            raise forms.ValidationError("Formato documenti non valido.")

        documents = []
        for row in payload:
            if not isinstance(row, dict):
                continue
            name = str(row.get("name") or "").strip()
            url = str(row.get("url") or "").strip()
            date_value = str(row.get("date") or "").strip()
            size_value = str(row.get("size") or "").strip()
            if not any([name, url, date_value, size_value]):
                continue
            documents.append(
                {
                    "name": name or url or "Documento",
                    "url": url,
                    "date": date_value,
                    "size": size_value,
                    "category": category,
                }
            )
        return documents

    def __init__(self, *args, **kwargs):
        list_suggestions = kwargs.pop("list_suggestions", None) or {}
        work_machine = kwargs.pop("work_machine", None)
        self._pop_assignment_kwargs(kwargs)
        super().__init__(*args, **kwargs)
        self.list_suggestions = list_suggestions
        self.work_machine = work_machine or getattr(self.instance, "work_machine", None)
        self._original_extra_columns = (
            dict(self.instance.extra_columns)
            if self.instance and self.instance.pk and isinstance(self.instance.extra_columns, dict)
            else {}
        )
        self._setup_category_fields(work_machine_only=True)

        if self.work_machine:
            for field_name in self.machine_field_names:
                self.initial.setdefault(field_name, getattr(self.work_machine, field_name, None))
        else:
            self.initial.setdefault("maintenance_reminder_days", 30)
        for field_name, meta in self.document_field_map.items():
            self.initial.setdefault(field_name, self._documents_from_extra(meta[0]))

        for field_name in [
            "reparto",
            "manufacturer",
            "model",
            "assignment_to",
            "assignment_reparto",
            "assignment_location",
        ]:
            suggestions = list_suggestions.get(field_name, [])
            if field_name in self.fields and suggestions:
                self.fields[field_name].widget.attrs["list"] = f"list_{field_name}"

        self.fields["periodic_verification_ids"].queryset = PeriodicVerification.objects.order_by("name", "id")
        self.fields["periodic_verification_ids"].help_text = "Collega la macchina a uno o piu piani di manutenzione periodica."
        if self.instance and self.instance.pk:
            self.initial["periodic_verification_ids"] = list(
                self.instance.periodic_verifications.order_by("name", "id").values_list("id", flat=True)
            )
            selected_employee = ""
            if self.instance.assigned_legacy_user_id:
                for key, details in self.assignment_employee_details.items():
                    if str(details.get("legacy_user_id") or "") == str(self.instance.assigned_legacy_user_id):
                        selected_employee = key
                        break
            if selected_employee:
                self.initial.setdefault("assignment_employee_id", selected_employee)
            elif self.instance.assignment_reparto and self.instance.assignment_to.startswith("Reparto "):
                self.initial.setdefault("assignment_mode", ASSIGNMENT_MODE_DEPARTMENT)
                self.initial.setdefault("assignment_department_value", self.instance.assignment_reparto)

            # Pre-popola le date native dal valore storico in extra_columns quando il
            # campo nativo è ancora vuoto (vedi AssetForm).
            for native_field in ("purchase_date", "production_date"):
                if getattr(self.instance, native_field, None):
                    continue
                legacy_value = _parse_legacy_date(self._original_extra_columns.get(native_field))
                if legacy_value:
                    self.initial.setdefault(native_field, legacy_value)

        self._setup_assignment_chooser_fields()
        _attach_input_css(self)
        for field_name in ["tcr_enabled", "cnc_controlled", "five_axes"]:
            self.fields[field_name].widget.attrs["class"] = ""
        if "assignment_mode" in self.fields:
            self.fields["assignment_mode"].widget.attrs["class"] = ""
        for field_name in ["include_in_plant_layout"]:
            if field_name in self.fields:
                self.fields[field_name].widget.attrs["class"] = ""

    def clean_maintenance_reminder_days(self):
        value = self.cleaned_data.get("maintenance_reminder_days")
        if value in (None, ""):
            return 30
        return int(value)

    def clean(self):
        cleaned_data = super().clean()
        cleaned_data = self._validate_assignment_chooser(cleaned_data)
        selected_category = cleaned_data.get("asset_category")
        if selected_category and selected_category.base_asset_type != Asset.TYPE_WORK_MACHINE:
            self.add_error("asset_category", "Questa categoria non appartiene alle macchine di lavoro.")
        _richiedi_reparto(self, cleaned_data, non_it=True)
        for field_name, meta in self.document_field_map.items():
            category = meta[0]
            cleaned_data[field_name] = json.dumps(
                self._parse_document_payload(cleaned_data.get(field_name), category),
                ensure_ascii=False,
            )
        return self._validate_category_fields(cleaned_data)

    @transaction.atomic
    def save(self, commit: bool = True):
        asset: Asset = super().save(commit=False)
        asset.asset_type = Asset.TYPE_WORK_MACHINE

        source_key = (asset.source_key or getattr(self.work_machine, "source_key", "")).strip()
        if not source_key:
            source_key = self._ensure_manual_source_key()
        asset.source_key = source_key
        next_extra = dict(self._original_extra_columns)
        documents = []
        for field_name, meta in self.document_field_map.items():
            documents.extend(self._parse_document_payload(self.cleaned_data.get(field_name), meta[0]))
        if documents:
            next_extra["documents"] = documents
        else:
            next_extra.pop("documents", None)
        next_extra = self._apply_category_values(next_extra, self.cleaned_data)
        # Date acquisto/produzione ora native: scarta la copia storica in extra_columns
        # se il campo nativo è valorizzato (vedi AssetForm.save).
        for native_field in ("purchase_date", "production_date"):
            if getattr(asset, native_field, None):
                next_extra.pop(native_field, None)
        asset.extra_columns = next_extra
        self._apply_assignment_chooser(asset)

        if not commit:
            return asset

        asset.save()

        machine = self.work_machine or getattr(asset, "work_machine", None)
        if machine is None:
            machine = WorkMachine(asset=asset)
        machine.source_key = source_key
        for field_name in self.machine_field_names:
            setattr(machine, field_name, self.cleaned_data.get(field_name))
        machine.save()
        asset.periodic_verifications.set(self.cleaned_data.get("periodic_verification_ids") or [])

        self.instance = asset
        self.work_machine = machine
        return asset


class PeriodicVerificationForm(forms.ModelForm):
    asset_ids = forms.ModelMultipleChoiceField(
        required=False,
        queryset=Asset.objects.none(),
        label="Asset coinvolti",
        widget=forms.SelectMultiple(attrs={"size": 7, "data-pv-asset-select": "1"}),
    )

    class Meta:
        model = PeriodicVerification
        fields = [
            "name",
            "supplier",
            "frequency_months",
            "last_verification_date",
            "next_verification_date",
            "is_active",
            "notes",
        ]
        labels = {
            "name": "Nome piano",
            "supplier": "Fornitore manutenzione",
            "frequency_months": "Cadenza (mesi)",
            "last_verification_date": "Ultima verifica",
            "next_verification_date": "Prossima verifica",
            "is_active": "Piano attivo",
            "notes": "Note",
        }
        widgets = {
            "last_verification_date": forms.DateInput(attrs={"type": "date"}),
            "next_verification_date": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        actor = kwargs.pop("actor", None)
        preselected_asset_id = kwargs.pop("preselected_asset_id", 0)
        asset_queryset = kwargs.pop("asset_queryset", None)
        super().__init__(*args, **kwargs)
        self.actor = actor
        self._asset_queryset_limited = asset_queryset is not None
        self.fields["asset_ids"].queryset = (
            asset_queryset if asset_queryset is not None else Asset.objects.all()
        ).order_by("reparto", "name", "asset_tag")
        self.fields["frequency_months"].help_text = "Esempi: 1, 2, 3, 6, 12."
        self.fields["asset_ids"].help_text = "Puoi collegare piu asset allo stesso piano di manutenzione periodica."
        self.fields["asset_ids"].widget.attrs["data-pv-asset-select"] = "1"
        if self.instance and self.instance.pk:
            self.initial["asset_ids"] = list(self.instance.assets.order_by("reparto", "name", "asset_tag").values_list("id", flat=True))
        elif preselected_asset_id:
            self.initial["asset_ids"] = [int(preselected_asset_id)]
        _attach_input_css(self)
        self.fields["is_active"].widget.attrs["class"] = ""

    def clean_frequency_months(self):
        value = int(self.cleaned_data.get("frequency_months") or 0)
        if value <= 0:
            raise forms.ValidationError("Inserisci una cadenza in mesi maggiore di zero.")
        return value

    @transaction.atomic
    def save(self, commit=True):
        instance: PeriodicVerification = super().save(commit=False)
        if not instance.pk and getattr(self.actor, "is_authenticated", False):
            instance.created_by = self.actor
        if not instance.next_verification_date and instance.last_verification_date and instance.frequency_months:
            from .models import _add_months

            instance.next_verification_date = _add_months(instance.last_verification_date, instance.frequency_months)
        if commit:
            instance.save()
            selected_assets = list(self.cleaned_data.get("asset_ids") or [])
            if self._asset_queryset_limited and instance.pk:
                editable_ids = set(self.fields["asset_ids"].queryset.values_list("id", flat=True))
                preserved_assets = list(instance.assets.exclude(id__in=editable_ids))
                instance.assets.set([*preserved_assets, *selected_assets])
            else:
                instance.assets.set(selected_assets)
        return instance


class AssistanceContractForm(forms.ModelForm):
    class Meta:
        model = AssistanceContract
        fields = [
            "supplier",
            "code",
            "title",
            "contract_type",
            "asset",
            "asset_category",
            "document",
            "start_date",
            "end_date",
            "is_active",
            "periodic_cost_eur",
            "sla_description",
            "coverage_summary",
            "notes",
        ]
        labels = {
            "supplier": "Fornitore",
            "code": "Codice contratto",
            "title": "Titolo",
            "contract_type": "Tipo contratto",
            "asset": "Asset",
            "asset_category": "Categoria asset",
            "document": "Documento",
            "start_date": "Data inizio",
            "end_date": "Data fine",
            "is_active": "Contratto attivo",
            "periodic_cost_eur": "Costo periodico (EUR)",
            "sla_description": "SLA base",
            "coverage_summary": "Copertura",
            "notes": "Note",
        }
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
            "coverage_summary": forms.Textarea(attrs={"rows": 3}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        locked_asset = kwargs.pop("locked_asset", None)
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk and locked_asset is None:
            locked_asset = self.instance.asset
        self.locked_asset = locked_asset

        current_supplier_id = getattr(self.instance, "supplier_id", None)
        current_document_id = getattr(self.instance, "document_id", None)
        current_category_id = getattr(self.instance, "asset_category_id", None)

        selected_supplier_id = None
        if self.is_bound:
            selected_supplier_id = self.data.get(self.add_prefix("supplier")) or self.data.get("supplier")
        elif current_supplier_id:
            selected_supplier_id = current_supplier_id
        else:
            selected_supplier_id = self.initial.get("supplier")

        self.fields["supplier"].queryset = Fornitore.objects.filter(Q(is_active=True) | Q(pk=current_supplier_id)).order_by(
            "ragione_sociale",
            "id",
        )
        self.fields["asset"].required = False
        self.fields["asset"].queryset = Asset.objects.order_by("name", "asset_tag", "id")
        self.fields["asset_category"].required = False
        self.fields["asset_category"].queryset = AssetCategory.objects.filter(
            Q(is_active=True) | Q(pk=current_category_id)
        ).order_by("sort_order", "label", "id")

        if self.locked_asset is not None:
            self.fields["asset"].queryset = Asset.objects.filter(pk=self.locked_asset.pk)
            self.fields["asset"].required = False
            self.initial["asset"] = self.locked_asset.pk
            self.fields["asset"].widget = forms.HiddenInput()

        document_qs = FornitoreDocumento.objects.none()
        if selected_supplier_id:
            document_qs = FornitoreDocumento.objects.filter(fornitore_id=selected_supplier_id).order_by(
                "-uploaded_at",
                "nome",
                "id",
            )
        if current_document_id:
            document_qs = FornitoreDocumento.objects.filter(Q(pk=current_document_id) | Q(pk__in=document_qs.values("pk")))
        self.fields["document"].required = False
        self.fields["document"].queryset = document_qs

        self.fields["supplier"].help_text = "Usa il fornitore reale gia presente in anagrafica."
        self.fields["asset"].help_text = "Opzionale: collega il contratto a un singolo asset."
        self.fields["asset_category"].help_text = "Opzionale: alternativa al singolo asset per contratti di categoria."
        self.fields["document"].help_text = "Opzionale: collega un documento gia caricato sul fornitore."
        self.fields["coverage_summary"].help_text = "Descrizione sintetica di cosa e incluso."
        self.fields["sla_description"].help_text = "Esempio: presa in carico 8h, onsite 24h."
        _attach_input_css(self)
        self.fields["is_active"].widget.attrs["class"] = ""
        if isinstance(self.fields["asset"].widget, forms.HiddenInput):
            self.fields["asset"].widget.attrs.pop("class", None)

    def clean_code(self):
        return (self.cleaned_data.get("code") or "").strip()

    def clean_title(self):
        return (self.cleaned_data.get("title") or "").strip()

    def clean_sla_description(self):
        return (self.cleaned_data.get("sla_description") or "").strip()

    def clean_coverage_summary(self):
        return (self.cleaned_data.get("coverage_summary") or "").strip()

    def clean_notes(self):
        return (self.cleaned_data.get("notes") or "").strip()

    def clean(self):
        cleaned_data = super().clean()
        asset = self.locked_asset or cleaned_data.get("asset")
        asset_category = cleaned_data.get("asset_category")
        supplier = cleaned_data.get("supplier")
        document = cleaned_data.get("document")

        if self.locked_asset is not None:
            cleaned_data["asset"] = self.locked_asset
        if asset is not None and asset_category is not None:
            self.add_error("asset_category", "Scegli un contratto per asset oppure per categoria, non entrambi.")
        if document is not None and supplier is not None and document.fornitore_id != supplier.id:
            self.add_error("document", "Il documento selezionato appartiene a un fornitore diverso.")
        return cleaned_data


class SoftwareLicenseForm(forms.ModelForm):
    assigned_employee_id = forms.ChoiceField(required=False, label="Dipendente anagrafica")
    inventory_key = forms.ChoiceField(required=False, label="Software dell'inventario")

    class Meta:
        model = SoftwareLicense
        fields = [
            "category",
            "vendor",
            "product_name",
            "edition",
            "license_reference",
            "account_email",
            "asset",
            "seats_total",
            "seats_used",
            "purchase_date",
            "renewal_date",
            "expiry_date",
            "auto_renew",
            "is_active",
            "inventory_key",
            "notes",
        ]
        labels = {
            "category": "Categoria",
            "vendor": "Vendor / fornitore",
            "product_name": "Prodotto",
            "edition": "Edizione / piano",
            "license_reference": "Codice licenza",
            "account_email": "Account / tenant",
            "asset": "Asset",
            "seats_total": "Posti acquistati",
            "seats_used": "Posti utilizzati",
            "purchase_date": "Data acquisto",
            "renewal_date": "Data rinnovo",
            "expiry_date": "Data scadenza",
            "auto_renew": "Rinnovo automatico",
            "is_active": "Licenza attiva",
            "notes": "Note",
        }
        widgets = {
            "purchase_date": forms.DateInput(attrs={"type": "date"}),
            "renewal_date": forms.DateInput(attrs={"type": "date"}),
            "expiry_date": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        locked_asset = kwargs.pop("locked_asset", None)
        locked_employee_id = str(kwargs.pop("locked_employee_id", "") or "").strip()
        employee_choices = list(kwargs.pop("employee_choices", []) or [])
        employee_details = dict(kwargs.pop("employee_details", {}) or {})
        super().__init__(*args, **kwargs)

        if self.instance and self.instance.pk and locked_asset is None:
            locked_asset = self.instance.asset
        current_employee_id = str(getattr(self.instance, "assigned_anagrafica_id", "") or "").strip()
        if not current_employee_id and getattr(self.instance, "assigned_legacy_user_id", None):
            for choice_id, payload in employee_details.items():
                if str(payload.get("legacy_user_id") or "").strip() == str(self.instance.assigned_legacy_user_id):
                    current_employee_id = str(choice_id)
                    break

        self.locked_asset = locked_asset
        self.locked_employee_id = locked_employee_id
        self.employee_details = employee_details

        selected_employee_id = ""
        if self.is_bound:
            selected_employee_id = (
                self.data.get(self.add_prefix("assigned_employee_id"))
                or self.data.get("assigned_employee_id")
                or ""
            ).strip()
        elif locked_employee_id:
            selected_employee_id = locked_employee_id
        else:
            selected_employee_id = current_employee_id

        self.fields["asset"].required = False
        self.fields["asset"].queryset = Asset.objects.order_by("name", "asset_tag", "id")
        if self.locked_asset is not None:
            self.fields["asset"].queryset = Asset.objects.filter(pk=self.locked_asset.pk)
            self.initial["asset"] = self.locked_asset.pk
            self.fields["asset"].widget = forms.HiddenInput()

        if current_employee_id and current_employee_id not in {choice_id for choice_id, _ in employee_choices}:
            current_label = (
                (self.instance.assigned_to_display or "").strip()
                or f"Dipendente #{current_employee_id}"
            )
            employee_choices.append((current_employee_id, current_label))

        self.fields["assigned_employee_id"].choices = [("", "Non assegnata a dipendente"), *employee_choices]
        self.initial["assigned_employee_id"] = selected_employee_id
        if locked_employee_id:
            self.fields["assigned_employee_id"].widget = forms.HiddenInput()

        self.fields["asset"].help_text = "Opzionale: collega la licenza a un asset fisico."
        self.fields["assigned_employee_id"].help_text = (
            "Alternativa all'asset: assegna direttamente la licenza a un dipendente in anagrafica."
        )
        self.fields["account_email"].help_text = "Email, tenant o account di riferimento usato per la licenza."
        self.fields["license_reference"].help_text = "Seriale, contratto, product key o codice interno."
        self.fields["seats_used"].help_text = "Puoi lasciare 0 per licenze a stock non ancora assegnate."
        self._setup_inventory_key()
        self.order_fields(
            [
                "category",
                "vendor",
                "product_name",
                "edition",
                "license_reference",
                "account_email",
                "asset",
                "assigned_employee_id",
                "inventory_key",
                "seats_total",
                "seats_used",
                "purchase_date",
                "renewal_date",
                "expiry_date",
                "auto_renew",
                "is_active",
                "notes",
            ]
        )
        _attach_input_css(self)
        self.fields["auto_renew"].widget.attrs["class"] = ""
        self.fields["is_active"].widget.attrs["class"] = ""
        if isinstance(self.fields["asset"].widget, forms.HiddenInput):
            self.fields["asset"].widget.attrs.pop("class", None)
        if isinstance(self.fields["assigned_employee_id"].widget, forms.HiddenInput):
            self.fields["assigned_employee_id"].widget.attrs.pop("class", None)

    def _setup_inventory_key(self):
        """Elenco dei software dell'inventario (SOC): collegata la licenza, i PC con il software si contano da soli."""
        try:
            from security.services.software_catalog import catalog_choices

            choices = catalog_choices()
        except Exception:  # noqa: BLE001 - senza inventario il form delle licenze deve restare usabile
            choices = []
        current = (getattr(self.instance, "inventory_key", "") or "").strip()
        if current and current not in {key for key, _label in choices}:
            choices.append((current, f"{current.replace('|', ' · ')} (non più rilevato)"))
        self.fields["inventory_key"].choices = [("", "Non collegata all'inventario"), *choices]
        self.fields["inventory_key"].help_text = (
            "Collega la licenza al software rilevato sui PC (inventario importato nel SOC): "
            "l'elenco mostra su quanti PC è installato e avvisa se supera i posti acquistati."
        )

    def clean_vendor(self):
        return (self.cleaned_data.get("vendor") or "").strip()

    def clean_product_name(self):
        return (self.cleaned_data.get("product_name") or "").strip()

    def clean_edition(self):
        return (self.cleaned_data.get("edition") or "").strip()

    def clean_license_reference(self):
        return (self.cleaned_data.get("license_reference") or "").strip()

    def clean_account_email(self):
        return (self.cleaned_data.get("account_email") or "").strip()

    def clean_notes(self):
        return (self.cleaned_data.get("notes") or "").strip()

    def clean(self):
        cleaned_data = super().clean()
        asset = self.locked_asset or cleaned_data.get("asset")
        selected_employee_id = (self.locked_employee_id or cleaned_data.get("assigned_employee_id") or "").strip()
        employee_payload = self.employee_details.get(selected_employee_id) if selected_employee_id else None

        if self.locked_asset is not None:
            cleaned_data["asset"] = self.locked_asset
        if self.locked_employee_id:
            cleaned_data["assigned_employee_id"] = self.locked_employee_id
            selected_employee_id = self.locked_employee_id
            employee_payload = self.employee_details.get(selected_employee_id) if selected_employee_id else None

        if asset is not None and selected_employee_id:
            self.add_error("assigned_employee_id", "Scegli un asset oppure un dipendente, non entrambi.")
        if selected_employee_id and employee_payload is None:
            self.add_error("assigned_employee_id", "Seleziona un dipendente anagrafica valido.")

        seats_total = cleaned_data.get("seats_total")
        seats_used = cleaned_data.get("seats_used")
        if seats_total is not None and seats_used is not None and seats_used > seats_total:
            self.add_error("seats_used", "I posti utilizzati non possono superare i posti acquistati.")

        cleaned_data["_assigned_employee_payload"] = employee_payload or {}
        return cleaned_data

    @transaction.atomic
    def save(self, commit=True):
        instance: SoftwareLicense = super().save(commit=False)
        employee_payload = dict(self.cleaned_data.get("_assigned_employee_payload") or {})
        selected_employee_id = str(self.cleaned_data.get("assigned_employee_id") or self.locked_employee_id or "").strip()

        if selected_employee_id and employee_payload:
            instance.asset = None
            instance.assigned_anagrafica_id = int(selected_employee_id)
            instance.assigned_legacy_user_id = (
                int(employee_payload["legacy_user_id"])
                if str(employee_payload.get("legacy_user_id") or "").strip()
                else None
            )
            instance.assigned_to_display = str(employee_payload.get("display_name") or "").strip()
            instance.assigned_reparto = str(employee_payload.get("reparto") or "").strip()
        elif instance.asset_id:
            instance.assigned_anagrafica_id = None
            instance.assigned_legacy_user_id = None
            instance.assigned_to_display = ""
            instance.assigned_reparto = ""
        else:
            instance.assigned_anagrafica_id = None
            instance.assigned_legacy_user_id = None
            instance.assigned_to_display = ""
            instance.assigned_reparto = ""

        if commit:
            instance.full_clean()
            instance.save()
        return instance


class SoftwareLicenseRenewalForm(forms.ModelForm):
    """Rinnovo di una licenza: la nuova scadenza è obbligatoria, il resto facoltativo."""

    class Meta:
        model = SoftwareLicenseRenewal
        fields = [
            "period_end",
            "renewed_on",
            "period_start",
            "seats_total",
            "cost_eur",
            "supplier",
            "reference",
            "notes",
        ]
        labels = {
            "period_end": "Nuova scadenza",
            "renewed_on": "Data rinnovo",
            "period_start": "Inizio periodo",
            "seats_total": "Posti acquistati",
            "cost_eur": "Costo (€)",
            "supplier": "Fornitore",
            "reference": "Riferimento ordine / fattura",
            "notes": "Note",
        }
        widgets = {
            "period_end": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "renewed_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "period_start": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "notes": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["period_end"].required = True
        self.fields["renewed_on"].required = False
        self.fields["supplier"].required = False
        self.fields["supplier"].queryset = Fornitore.objects.filter(is_active=True).order_by("ragione_sociale", "id")
        self.fields["seats_total"].help_text = "Lascia vuoto per non cambiare i posti della licenza."

    def clean(self):
        cleaned_data = super().clean()
        period_start = cleaned_data.get("period_start")
        period_end = cleaned_data.get("period_end")
        if period_start and period_end and period_end < period_start:
            self.add_error("period_end", "La nuova scadenza non può essere precedente all'inizio del periodo.")
        cost = cleaned_data.get("cost_eur")
        if cost is not None and cost < 0:
            self.add_error("cost_eur", "Il costo non può essere negativo.")
        if not cleaned_data.get("renewed_on"):
            cleaned_data["renewed_on"] = timezone.localdate()
        cleaned_data["reference"] = (cleaned_data.get("reference") or "").strip()
        cleaned_data["notes"] = (cleaned_data.get("notes") or "").strip()
        return cleaned_data


def _plant_marker_position_changes(before: dict, after: dict) -> list[tuple[int, str]]:
    """(asset_id, «collocata»|«spostata»|«tolta») tra le posizioni prima e dopo il salvataggio.

    Il segnaposto 50/50 vale come «non collocata»; sotto i 2 punti percentuali di
    distanza è un ritocco, non uno spostamento."""
    def placed(pos):
        return pos is not None and not (abs(pos[0] - 50) < 0.01 and abs(pos[1] - 50) < 0.01)

    changes: list[tuple[int, str]] = []
    for asset_id in sorted(set(before) | set(after)):
        old, new = before.get(asset_id), after.get(asset_id)
        if placed(new) and not placed(old):
            changes.append((asset_id, "collocata"))
        elif placed(old) and not placed(new):
            changes.append((asset_id, "tolta"))
        elif placed(old) and placed(new) and max(abs(old[0] - new[0]), abs(old[1] - new[1])) >= 2:
            changes.append((asset_id, "spostata"))
    return changes


class PlantLayoutForm(forms.ModelForm):
    # FileField e non ImageField: il campo immagine di Django scarterebbe il PDF
    # prima di clean_image, che lo converte in PNG e poi verifica il raster.
    image = forms.FileField(required=False, label="Planimetria (PNG, JPG o PDF)")
    areas_payload = forms.CharField(required=False, widget=forms.HiddenInput())
    markers_payload = forms.CharField(required=False, widget=forms.HiddenInput())

    class Meta:
        model = PlantLayout
        fields = ["category", "name", "description", "image", "is_active"]
        labels = {
            "category": "Categoria mappa",
            "name": "Nome planimetria",
            "description": "Descrizione",
            "image": "Planimetria (PNG, JPG o PDF)",
            "is_active": "Usa come mappa attiva",
        }
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].help_text = "Esempi: Officina, TVCC, Sistema allarme."
        self.fields["image"].widget.attrs["accept"] = ".png,.jpg,.jpeg,.pdf"
        self.fields["image"].help_text = "PNG, JPG o PDF (del PDF si usa la prima pagina). Dopo il caricamento puoi ruotarla e ritagliarla."
        self.fields["description"].help_text = "Nota interna facoltativa per capire versione o piano."
        self.fields["is_active"].widget.attrs["class"] = ""
        _attach_input_css(self)
        self.area_rows_input: list[dict[str, object]] = []
        self.marker_rows_input: list[dict[str, object]] = []

    def _normalize_hex(self, value: str | None, *, fallback: str = "#2563EB") -> str:
        row = str(value or "").strip().upper()
        if HEX_COLOR_RE.match(row):
            return row
        return fallback

    def _parse_json_list(self, raw_value, *, label: str) -> list[dict]:
        if not raw_value:
            return []
        try:
            payload = json.loads(raw_value)
        except (TypeError, ValueError, json.JSONDecodeError):
            raise forms.ValidationError(f"{label}: formato non valido.")
        if not isinstance(payload, list):
            raise forms.ValidationError(f"{label}: formato non valido.")
        rows: list[dict] = []
        for row in payload:
            if isinstance(row, dict):
                rows.append(row)
        return rows

    def _to_int(self, value, *, default: int = 0) -> int:
        try:
            return int(str(value).strip())
        except (TypeError, ValueError, AttributeError):
            return default

    def _to_percent(self, value, *, label: str, minimum: float = 0.0, maximum: float = 100.0) -> float:
        try:
            number = round(float(value), 2)
        except (TypeError, ValueError):
            raise forms.ValidationError(f"{label}: coordinata non valida.")
        if number < minimum or number > maximum:
            raise forms.ValidationError(f"{label}: il valore deve essere compreso tra {minimum:g} e {maximum:g}.")
        return number

    def clean_image(self):
        upload = self.cleaned_data.get("image")
        if upload:
            ext = Path(getattr(upload, "name", "") or "").suffix.lower()
            if ext == ".pdf":
                from .services.plant_layout_image import pdf_to_png_upload

                try:
                    upload = pdf_to_png_upload(upload)
                except ValueError as exc:
                    raise forms.ValidationError(str(exc)) from exc
                except Exception as exc:
                    raise forms.ValidationError("Il PDF non si legge: esportalo di nuovo o caricalo come PNG/JPG.") from exc
                ext = ".png"
            if ext not in {".png", ".jpg", ".jpeg"}:
                raise forms.ValidationError("Carica una planimetria PNG, JPG o PDF.")
            size = int(getattr(upload, "size", 0) or 0)
            if size > 10 * 1024 * 1024:
                raise forms.ValidationError("La planimetria non puo superare 10 MB.")
            return clean_image_upload(
                upload, extensions={".png", ".jpg", ".jpeg"}, max_bytes=10 * 1024 * 1024, label="Planimetria"
            )
        if self.instance and self.instance.pk and self.instance.image:
            return self.instance.image
        raise forms.ValidationError("Carica una planimetria PNG, JPG o PDF.")

    def clean(self):
        cleaned_data = super().clean()
        area_rows = []
        marker_rows = []
        raw_area_rows = self._parse_json_list(cleaned_data.get("areas_payload"), label="Reparti")
        raw_marker_rows = self._parse_json_list(cleaned_data.get("markers_payload"), label="Marker")

        existing_area_ids = set()
        existing_marker_ids = set()
        # Allinea l'insieme accettato a quello che l'editor offre nel selettore
        # (_plant_layout_machine_queryset): non solo WORK_MACHINE ma tutti gli
        # asset non-IT, escludendo le categorie IT / physical-security. Senza
        # questo allineamento i marker su CNC/carroponte/altri asset di
        # produzione fallivano con "macchina non valida".
        excluded_category_ids = list(
            AssetCategory.objects.filter(
                Q(code__in=("information-technology", "physical-security"))
                | Q(code__startswith="information-technology")
                | Q(code__startswith="physical-security")
            ).values_list("id", flat=True)
        )
        machine_assets = {
            asset.id: asset
            for asset in Asset.objects.exclude(asset_type__in=IT_DEVICE_TYPES)
            .exclude(asset_category_id__in=excluded_category_ids)
            .only(
                "id",
                "name",
                "asset_tag",
                "reparto",
                "status",
            )
        }
        placed_asset_ids = set()

        for index, row in enumerate(raw_area_rows, start=1):
            area_id = self._to_int(row.get("id"))
            if area_id:
                if area_id in existing_area_ids:
                    raise forms.ValidationError("Reparti duplicati nel payload editor.")
                existing_area_ids.add(area_id)
            x = self._to_percent(row.get("x_percent"), label=f"Reparto {index} - X")
            y = self._to_percent(row.get("y_percent"), label=f"Reparto {index} - Y")
            width = self._to_percent(row.get("width_percent"), label=f"Reparto {index} - larghezza", minimum=0.5)
            height = self._to_percent(row.get("height_percent"), label=f"Reparto {index} - altezza", minimum=0.5)
            if x + width > 100.0:
                width = round(100.0 - x, 2)
            if y + height > 100.0:
                height = round(100.0 - y, 2)
            if width <= 0 or height <= 0:
                raise forms.ValidationError(f"Reparto {index}: area fuori dai limiti della planimetria.")
            punti = self._area_points(row.get("punti"), index)
            area_rows.append(
                {
                    "id": area_id or None,
                    "name": str(row.get("name") or "").strip()[:120] or f"Reparto {index}",
                    "reparto_code": str(row.get("reparto_code") or "").strip()[:120],
                    "color": self._normalize_hex(row.get("color")),
                    "notes": str(row.get("notes") or "").strip()[:255],
                    "x_percent": x,
                    "y_percent": y,
                    "width_percent": width,
                    "height_percent": height,
                    "punti": punti,
                    "sort_order": self._to_int(row.get("sort_order"), default=index * 10),
                }
            )

        for index, row in enumerate(raw_marker_rows, start=1):
            marker_id = self._to_int(row.get("id"))
            if marker_id:
                if marker_id in existing_marker_ids:
                    raise forms.ValidationError("Marker duplicati nel payload editor.")
                existing_marker_ids.add(marker_id)
            asset_id = self._to_int(row.get("asset_id"))
            if asset_id not in machine_assets:
                raise forms.ValidationError(f"Marker {index}: macchina non valida.")
            if asset_id in placed_asset_ids:
                raise forms.ValidationError("Ogni macchina puo comparire una sola volta sulla planimetria.")
            placed_asset_ids.add(asset_id)
            marker_rows.append(
                {
                    "id": marker_id or None,
                    "asset_id": asset_id,
                    "label": str(row.get("label") or "").strip()[:120],
                    "x_percent": self._to_percent(row.get("x_percent"), label=f"Marker {index} - X"),
                    "y_percent": self._to_percent(row.get("y_percent"), label=f"Marker {index} - Y"),
                    "sort_order": self._to_int(row.get("sort_order"), default=index * 10),
                }
            )

        cleaned_data["area_rows"] = area_rows
        cleaned_data["marker_rows"] = marker_rows
        self.area_rows_input = area_rows
        self.marker_rows_input = marker_rows
        return cleaned_data

    def _area_points(self, raw, index: int) -> list[list[float]]:
        """Vertici di un reparto a forma libera; lista vuota = rettangolo."""
        if not raw:
            return []
        if not isinstance(raw, list) or not (PlantLayoutArea.MIN_PUNTI <= len(raw) <= PlantLayoutArea.MAX_PUNTI):
            raise forms.ValidationError(
                f"Reparto {index}: la forma libera vuole da {PlantLayoutArea.MIN_PUNTI} a {PlantLayoutArea.MAX_PUNTI} punti."
            )
        punti = []
        for coppia in raw:
            if not isinstance(coppia, (list, tuple)) or len(coppia) != 2:
                raise forms.ValidationError(f"Reparto {index}: punto della forma non valido.")
            punti.append([
                self._to_percent(coppia[0], label=f"Reparto {index} - punto X"),
                self._to_percent(coppia[1], label=f"Reparto {index} - punto Y"),
            ])
        return punti

    @transaction.atomic
    def save(self, commit: bool = True):
        layout: PlantLayout = super().save(commit=commit)
        if not commit:
            return layout

        existing_areas = {row.id: row for row in PlantLayoutArea.objects.filter(layout=layout)}
        keep_area_ids: list[int] = []
        for index, row in enumerate(self.cleaned_data.get("area_rows", []), start=1):
            area = existing_areas.get(row["id"]) if row.get("id") else PlantLayoutArea(layout=layout)
            area.name = row["name"]
            area.reparto_code = row["reparto_code"]
            area.color = row["color"]
            area.notes = row["notes"]
            area.x_percent = row["x_percent"]
            area.y_percent = row["y_percent"]
            area.width_percent = row["width_percent"]
            area.height_percent = row["height_percent"]
            # forma libera: i vertici comandano e il riquadro si ricalcola da loro
            area.punti = []
            if row.get("punti"):
                area.imposta_punti(row["punti"])
            area.sort_order = row["sort_order"] or index * 10
            area.save()
            keep_area_ids.append(area.id)
        area_qs = PlantLayoutArea.objects.filter(layout=layout)
        if keep_area_ids:
            area_qs.exclude(id__in=keep_area_ids).delete()
        else:
            area_qs.delete()

        existing_markers = {row.id: row for row in PlantLayoutMarker.objects.filter(layout=layout)}
        existing_by_asset = {row.asset_id: row for row in existing_markers.values()}
        before = {row.asset_id: (float(row.x_percent), float(row.y_percent)) for row in existing_markers.values()}
        # Un asset puo' avere un solo marker per layout (UniqueConstraint
        # layout+asset): deduplichiamo il payload tenendo l'ultima riga per
        # asset, cosi due righe sullo stesso asset non causano un INSERT
        # duplicato.
        deduped_rows: dict[int, dict] = {}
        for index, row in enumerate(self.cleaned_data.get("marker_rows", []), start=1):
            row = {**row, "_order": index}
            deduped_rows[row["asset_id"]] = row

        # Cancelliamo prima gli orfani: senza questo, un asset spostato da un
        # marker a un altro (o un id riga non riconosciuto) genererebbe un
        # INSERT (layout, asset) che collide col vincolo UNIQUE prima della
        # rimozione del vecchio marker.
        keep_marker_ids: list[int] = []
        for row in deduped_rows.values():
            existing = existing_markers.get(row["id"]) if row.get("id") else existing_by_asset.get(row["asset_id"])
            if existing is not None:
                keep_marker_ids.append(existing.id)
        marker_qs = PlantLayoutMarker.objects.filter(layout=layout)
        if keep_marker_ids:
            marker_qs.exclude(id__in=keep_marker_ids).delete()
        else:
            marker_qs.delete()

        for row in deduped_rows.values():
            # Riconciliamo per id riga se valido, altrimenti per asset (cosi un
            # marker gia' esistente sull'asset viene aggiornato, non duplicato).
            marker = existing_markers.get(row["id"]) if row.get("id") else None
            if marker is None:
                marker = existing_by_asset.get(row["asset_id"]) or PlantLayoutMarker(layout=layout)
            marker.asset_id = row["asset_id"]
            marker.label = row["label"]
            marker.x_percent = row["x_percent"]
            marker.y_percent = row["y_percent"]
            marker.sort_order = row["sort_order"] or row["_order"] * 10
            marker.is_visible = True
            marker.save()

        self.position_changes = _plant_marker_position_changes(
            before, {row["asset_id"]: (float(row["x_percent"]), float(row["y_percent"])) for row in deduped_rows.values()}
        )
        return layout


class AssetLabelTemplateForm(forms.ModelForm):
    body_fields_payload = forms.CharField(required=False, widget=forms.HiddenInput())

    class Meta:
        model = AssetLabelTemplate
        fields = [
            "name",
            "page_width_mm",
            "page_height_mm",
            "qr_size_mm",
            "qr_position",
            "show_logo",
            "logo_file",
            "logo_height_mm",
            "logo_alignment",
            "title_font_size_pt",
            "body_font_size_pt",
            "show_border",
            "border_radius_mm",
            "show_field_labels",
            "show_target_label",
            "show_help_text",
            "show_target_url",
            "background_color",
            "border_color",
            "text_color",
            "accent_color",
            "title_primary_field",
            "title_secondary_field",
        ]
        labels = {
            "name": "Nome template",
            "page_width_mm": "Larghezza etichetta (mm)",
            "page_height_mm": "Altezza etichetta (mm)",
            "qr_size_mm": "Dimensione QR (mm)",
            "qr_position": "Posizione QR",
            "show_logo": "Mostra logo",
            "logo_file": "Logo personalizzato",
            "logo_height_mm": "Altezza logo (mm)",
            "logo_alignment": "Allineamento logo",
            "title_font_size_pt": "Font titolo (pt)",
            "body_font_size_pt": "Font contenuto (pt)",
            "show_border": "Mostra bordo",
            "border_radius_mm": "Raggio bordo (mm)",
            "show_field_labels": "Mostra etichette campo",
            "show_target_label": "Mostra target QR",
            "show_help_text": "Mostra testo guida",
            "show_target_url": "Mostra URL/Percorso target",
            "background_color": "Sfondo",
            "border_color": "Colore bordo",
            "text_color": "Colore testo",
            "accent_color": "Colore evidenza",
            "title_primary_field": "Titolo principale",
            "title_secondary_field": "Titolo secondario",
        }

    def __init__(self, *args, **kwargs):
        field_choices = kwargs.pop("field_choices", None) or []
        super().__init__(*args, **kwargs)
        self.field_choices = [choice for choice in field_choices if choice and choice[0]]
        title_choices = [("", "-- Nessuno --"), *self.field_choices]
        self.fields["title_primary_field"].choices = self.field_choices
        self.fields["title_secondary_field"].choices = title_choices
        selected_body_fields = list(getattr(self.instance, "body_fields", None) or [])
        if not selected_body_fields:
            selected_body_fields = ["asset_type", "reparto", "serial_number"]
        self.initial.setdefault("body_fields_payload", json.dumps(selected_body_fields, ensure_ascii=False))

        for field_name in ["background_color", "border_color", "text_color", "accent_color"]:
            self.fields[field_name].widget = forms.TextInput(attrs={"type": "color"})
        for field_name in [
            "show_logo",
            "show_border",
            "show_field_labels",
            "show_target_label",
            "show_help_text",
            "show_target_url",
        ]:
            self.fields[field_name].widget.attrs["class"] = ""
        self.fields["logo_file"].widget.attrs["accept"] = ".png,.jpg,.jpeg"
        self.fields["name"].help_text = "Template usato per il PDF QR stampabile."
        self.fields["title_secondary_field"].help_text = "Puoi lasciarlo vuoto per avere un solo titolo."
        self.fields["logo_file"].help_text = "Se non carichi nulla viene usato il logo aziendale predefinito."
        _attach_input_css(self)

    def _valid_field_keys(self) -> set[str]:
        return {key for key, _label in self.field_choices}

    def _clean_hex(self, value: str, *, fallback: str) -> str:
        row = (value or "").strip()
        if len(row) == 7 and row.startswith("#"):
            digits = row[1:]
            if all(ch in "0123456789abcdefABCDEF" for ch in digits):
                return row.upper()
        return fallback

    def clean_title_primary_field(self):
        value = (self.cleaned_data.get("title_primary_field") or "").strip()
        if value not in self._valid_field_keys():
            raise forms.ValidationError("Seleziona un campo valido per il titolo principale.")
        return value

    def clean_title_secondary_field(self):
        value = (self.cleaned_data.get("title_secondary_field") or "").strip()
        if value and value not in self._valid_field_keys():
            raise forms.ValidationError("Seleziona un campo valido per il titolo secondario.")
        return value

    def clean_background_color(self):
        return self._clean_hex(self.cleaned_data.get("background_color"), fallback="#FFFFFF")

    def clean_border_color(self):
        return self._clean_hex(self.cleaned_data.get("border_color"), fallback="#111827")

    def clean_text_color(self):
        return self._clean_hex(self.cleaned_data.get("text_color"), fallback="#0F172A")

    def clean_accent_color(self):
        return self._clean_hex(self.cleaned_data.get("accent_color"), fallback="#1D4ED8")

    def clean_logo_file(self):
        upload = self.cleaned_data.get("logo_file")
        if not upload:
            return upload
        ext = Path(getattr(upload, "name", "") or "").suffix.lower()
        if ext not in {".png", ".jpg", ".jpeg"}:
            raise forms.ValidationError("Carica un file PNG o JPG.")
        size = int(getattr(upload, "size", 0) or 0)
        if size > 2 * 1024 * 1024:
            raise forms.ValidationError("Il logo non puo superare 2 MB.")
        return clean_image_upload(upload, extensions={".png", ".jpg", ".jpeg"}, max_bytes=2 * 1024 * 1024, label="Logo")

    def clean(self):
        cleaned_data = super().clean()
        raw_payload = cleaned_data.get("body_fields_payload")
        body_fields: list[str] = []
        if raw_payload:
            try:
                payload = json.loads(raw_payload)
            except (TypeError, ValueError, json.JSONDecodeError):
                raise forms.ValidationError("Selezione campi etichetta non valida.")
            if not isinstance(payload, list):
                raise forms.ValidationError("Selezione campi etichetta non valida.")
            valid_keys = self._valid_field_keys()
            for row in payload:
                key = str(row or "").strip()
                if key and key in valid_keys and key not in body_fields:
                    body_fields.append(key)
        cleaned_data["body_fields"] = body_fields
        return cleaned_data

    def save(self, commit=True):
        instance: AssetLabelTemplate = super().save(commit=False)
        instance.body_fields = self.cleaned_data.get("body_fields", [])
        if commit:
            instance.save()
        return instance


def _validate_workorder_relations(
    *,
    asset: Asset | None,
    verification: PeriodicVerification | None,
    maintenance_rule: MaintenanceRule | None,
    supplier: Fornitore | None,
    assistance_contract: AssistanceContract | None,
    add_error,
    keep_existing_coverage: bool = False,
) -> tuple[Fornitore | None, bool]:
    resolved_supplier = supplier
    covered_by_contract = bool(keep_existing_coverage)

    if verification is not None and asset is not None:
        if not verification.assets.filter(pk=asset.pk).exists():
            add_error("periodic_verification", "Il piano di manutenzione periodica selezionato non appartiene a questo asset.")
        elif resolved_supplier is None and verification.supplier_id:
            resolved_supplier = verification.supplier

    if maintenance_rule is not None and asset is not None:
        if maintenance_rule.asset_category_id != getattr(asset, "asset_category_id", None):
            add_error("maintenance_rule", "La regola selezionata non appartiene alla categoria dell'asset.")

    if assistance_contract is not None:
        if asset is not None and not assistance_contract.applies_to_asset(asset):
            add_error("assistance_contract", "Il contratto selezionato non copre questo asset.")
        if verification is not None and verification.supplier_id and verification.supplier_id != assistance_contract.supplier_id:
            add_error("assistance_contract", "Il contratto selezionato usa un fornitore diverso dalla verifica.")
        if resolved_supplier is not None and resolved_supplier.id != assistance_contract.supplier_id:
            add_error("assistance_contract", "Il contratto selezionato appartiene a un fornitore diverso.")
        resolved_supplier = assistance_contract.supplier
        covered_by_contract = True

    return resolved_supplier, covered_by_contract


class WorkOrderForm(forms.ModelForm):
    # Ditta esterna scritta a mano con suggerimenti dall'anagrafica fornitori:
    # se non esiste viene creata al salvataggio e resta per lo storico.
    supplier_name = forms.CharField(
        required=False,
        max_length=200,
        label="Ditta esterna",
        widget=forms.TextInput(attrs={"list": "wofSupplierOptions", "autocomplete": "off"}),
    )

    class Meta:
        model = WorkOrder
        fields = [
            "periodic_verification",
            "maintenance_rule",
            "supplier",
            "assistance_contract",
            "covered_by_contract",
            "execution_mode",
            "kind",
            "priority",
            "due_at",
            "status",
            "title",
            "description",
            "downtime_minutes",
            "assigned_to",
        ]
        labels = {
            "periodic_verification": "Manutenzione periodica collegata",
            "maintenance_rule": "Regola manutenzione",
            "supplier": "Fornitore",
            "assistance_contract": "Contratto assistenza",
            "covered_by_contract": "Copertura da contratto",
            "execution_mode": "Chi lo esegue",
            "kind": "Tipo intervento",
            "priority": "Priorità",
            "due_at": "Scadenza entro cui completare",
            "status": "Stato",
            "title": "Titolo",
            "description": "Descrizione",
            "downtime_minutes": "Fermo impianto (minuti)",
            "assigned_to": "Assegnato a",
        }
        widgets = {
            "periodic_verification": forms.Select(),
            "maintenance_rule": forms.Select(),
            "supplier": forms.HiddenInput(),
            "assistance_contract": forms.Select(),
            "assigned_to": forms.Select(),
            "description": forms.Textarea(attrs={"rows": 4}),
            "due_at": forms.DateTimeInput(
                format="%Y-%m-%dT%H:%M",
                attrs={"type": "datetime-local"},
            ),
        }

    def __init__(self, *args, **kwargs):
        self.asset = kwargs.pop("asset", None)
        self.prefill_payload = kwargs.pop("prefill_payload", None)
        self.is_edit = bool(kwargs.pop("is_edit", False))
        super().__init__(*args, **kwargs)
        self.pending_supplier_name = ""
        if self.prefill_payload is None:
            base_rule_id = 0
            raw_rule_value = self.initial.get("maintenance_rule") or getattr(self.instance, "maintenance_rule_id", None)
            try:
                base_rule_id = int(raw_rule_value or 0)
            except (TypeError, ValueError):
                base_rule_id = 0
            self.prefill_payload = build_workorder_prefill_payload(asset=self.asset, base_rule_id=base_rule_id)
        current_supplier_id = getattr(self.instance, "supplier_id", None)
        current_contract_id = getattr(self.instance, "assistance_contract_id", None)
        current_rule_id = getattr(self.instance, "maintenance_rule_id", None)

        self.fields["supplier"].queryset = Fornitore.objects.filter(Q(is_active=True) | Q(pk=current_supplier_id)).order_by(
            "ragione_sociale",
            "id",
        )
        self.fields["supplier"].required = False
        self.fields["supplier_name"].help_text = (
            "Scrivi per cercare fra i fornitori. Se la ditta non c'è, viene creata in anagrafica al salvataggio."
        )
        mode_field = self.fields["execution_mode"]
        mode_field.required = False
        mode_field.choices = [
            (WorkOrder.EXECUTION_INTERNAL, "Interno"),
            (WorkOrder.EXECUTION_EXTERNAL, "Esterno"),
        ]
        mode_field.widget = forms.RadioSelect(choices=mode_field.choices)
        if self.instance.pk:
            self.initial["execution_mode"] = self.instance.effective_execution_mode
        else:
            self.initial.setdefault("execution_mode", WorkOrder.EXECUTION_INTERNAL)
        if self.is_edit:
            # In modifica lo stato non si tocca: lo cambiano presa in carico e chiusura.
            del self.fields["status"]
            if self.instance.pk and self.instance.status != WorkOrder.STATUS_OPEN:
                # Intervento gia' chiuso: si corregge anche il resoconto («Cosa è stato fatto»).
                self.fields["resolution"] = forms.CharField(
                    required=False,
                    label="Cosa è stato fatto",
                    initial=self.instance.resolution,
                    widget=forms.Textarea(attrs={"rows": 4}),
                )
        else:
            self.fields["status"].required = False
            self.fields["status"].widget = forms.HiddenInput()
            self.fields["status"].initial = WorkOrder.STATUS_OPEN
            self.initial["status"] = WorkOrder.STATUS_OPEN
        self.fields["priority"].required = False
        self.fields["due_at"].required = False
        self.fields["due_at"].input_formats = ["%Y-%m-%dT%H:%M"]
        self.fields["due_at"].help_text = "Opzionale: se vuota, l'urgenza è indicata solo dalla priorità."
        verification_field = self.fields["periodic_verification"]
        verification_field.required = False
        verification_field.help_text = "Seleziona il piano di manutenzione periodica collegato per proporre il fornitore."
        verification_qs = PeriodicVerification.objects.none()
        if self.asset is not None:
            verification_qs = (
                self.asset.periodic_verifications.filter(is_active=True)
                .select_related("supplier")
                .order_by("name", "id")
            )
        verification_field.queryset = verification_qs
        rule_rows = []
        if self.asset is not None and getattr(self.asset, "asset_category_id", None):
            rule_rows = [
                row
                for row in resolve_asset_maintenance_rules(self.asset)
                if row["base_rule"].is_active and not row["is_disabled"]
            ]
        self.effective_rule_map = {row["base_rule"].id: row for row in rule_rows}
        rule_ids = list(self.effective_rule_map.keys())
        rule_qs = MaintenanceRule.objects.none()
        if rule_ids:
            rule_qs = MaintenanceRule.objects.select_related("intervention_template", "asset_category").filter(pk__in=rule_ids)
        if current_rule_id:
            rule_qs = MaintenanceRule.objects.select_related("intervention_template", "asset_category").filter(
                Q(pk=current_rule_id) | Q(pk__in=rule_qs.values("pk"))
            )
        self.fields["maintenance_rule"].required = False
        self.fields["maintenance_rule"].queryset = rule_qs.order_by("sort_order", "id")
        self.fields["maintenance_rule"].help_text = "Opzionale: collega il work order a una regola manutentiva effettiva dell'asset."
        self.fields["maintenance_rule"].label_from_instance = lambda rule: self._maintenance_rule_label(
            rule,
            self.effective_rule_map,
        )

        self.contract_rows = get_applicable_assistance_contracts(self.asset) if self.asset is not None else []
        contract_ids = [contract.id for contract in self.contract_rows]
        contract_qs = AssistanceContract.objects.none()
        if contract_ids:
            contract_qs = AssistanceContract.objects.select_related("supplier", "asset", "asset_category").filter(
                pk__in=contract_ids
            )
        if current_contract_id:
            contract_qs = AssistanceContract.objects.select_related("supplier", "asset", "asset_category").filter(
                Q(pk=current_contract_id) | Q(pk__in=contract_qs.values("pk"))
            )
        self.fields["assistance_contract"].required = False
        self.fields["assistance_contract"].queryset = contract_qs.order_by("supplier__ragione_sociale", "title", "id")
        self.fields["assistance_contract"].help_text = "Se presente, il contratto valorizza copertura e fornitore."
        self.fields["covered_by_contract"].required = False
        self.fields["covered_by_contract"].help_text = "Disponibile solo con un contratto selezionato."
        if self.asset is not None and not self.is_bound:
            verifications = list(verification_qs)
            if len(verifications) == 1:
                verification = verifications[0]
                self.initial.setdefault("periodic_verification", verification.pk)
                if verification.supplier_id:
                    self.initial.setdefault("supplier", verification.supplier_id)
            self._apply_prefill_defaults()
        from django.contrib.auth import get_user_model

        from .services import squadra_manutenzione

        User = get_user_model()
        current_assigned_id = getattr(self.instance, "assigned_to_id", None)
        self.fields["assigned_to"].required = False
        squadra = squadra_manutenzione.membri_squadra()
        self.uses_maintenance_team = squadra is not None
        if squadra is not None:
            assigned_qs = User.objects.filter(Q(pk__in=squadra.values("pk")) | Q(pk=current_assigned_id))
        else:
            assigned_qs = _utenti_in_forza(User.objects.all()) | User.objects.filter(pk=current_assigned_id)
        self.fields["assigned_to"].queryset = assigned_qs.order_by("first_name", "last_name", "username")
        self.fields["assigned_to"].label_from_instance = user_display_label
        self.fields["assigned_to"].help_text = (
            "Squadra manutenzione interna." if squadra is not None else "Opzionale: assegna l'intervento a un manutentore."
        )
        self.default_assignee = squadra_manutenzione.assegnatario_predefinito()
        if (
            self.default_assignee is not None
            and squadra is not None
            and not squadra.filter(pk=self.default_assignee.pk).exists()
        ):
            # Il predefinito deve stare nella squadra, altrimenti non sarebbe selezionabile.
            self.default_assignee = None
        if not self.is_bound:
            initial_supplier_id = self.initial.get("supplier") or getattr(self.instance, "supplier_id", None)
            if initial_supplier_id:
                supplier_obj = Fornitore.objects.filter(pk=initial_supplier_id).first()
                if supplier_obj is not None:
                    self.initial.setdefault("supplier_name", supplier_obj.ragione_sociale)
            if not self.instance.pk:
                # Un piano periodico o una regola con ditta propongono l'esecuzione
                # esterna; il solo contratto applicabile all'asset no: la
                # straordinaria parte interna e la ditta si sceglie se serve.
                payload = self.prefill_payload or {}
                verification_id = self.initial.get("periodic_verification")
                verification_supplier = None
                if verification_id:
                    verification_supplier = (
                        PeriodicVerification.objects.filter(pk=verification_id).values_list("supplier_id", flat=True).first()
                    )
                if payload.get("supplier") is not None or verification_supplier:
                    self.initial["execution_mode"] = WorkOrder.EXECUTION_EXTERNAL
            if (
                not self.instance.pk
                and self.default_assignee is not None
                and self.initial.get("execution_mode") == WorkOrder.EXECUTION_INTERNAL
            ):
                self.initial.setdefault("assigned_to", self.default_assignee.pk)
        _attach_input_css(self)
        self.fields["covered_by_contract"].widget.attrs["class"] = ""
        self.fields["execution_mode"].widget.attrs["class"] = ""

    @property
    def supplier_name_options(self) -> list[str]:
        return list(
            Fornitore.objects.filter(is_active=True)
            .order_by("ragione_sociale")
            .values_list("ragione_sociale", flat=True)
            .distinct()
        )

    def create_pending_supplier(self):
        """Crea la ditta scritta a mano che non era in anagrafica (dopo la validazione)."""
        name = (self.pending_supplier_name or "").strip()
        if not name:
            return None
        existing = Fornitore.objects.filter(ragione_sociale__iexact=name).order_by("-is_active", "id").first()
        if existing is not None:
            return existing
        return Fornitore.objects.create(
            ragione_sociale=name[:200],
            categoria=Fornitore.CATEGORIA_MANUTENZIONE,
            note="Creato da un intervento di manutenzione.",
        )

    def _apply_prefill_defaults(self) -> None:
        payload = self.prefill_payload or {}
        preferred_verification = payload.get("periodic_verification")
        preferred_rule = payload.get("maintenance_rule")
        preferred_contract = payload.get("contract") or (self.contract_rows[0] if self.contract_rows else None)
        preferred_supplier = payload.get("supplier")

        if preferred_verification is not None:
            self.initial.setdefault("periodic_verification", preferred_verification.id)
        if preferred_rule is not None:
            self.initial.setdefault("maintenance_rule", preferred_rule.id)
        if payload.get("kind"):
            self.initial.setdefault("kind", payload["kind"])
        if payload.get("title"):
            self.initial.setdefault("title", payload["title"])
        if payload.get("description"):
            self.initial.setdefault("description", payload["description"])
        if preferred_contract is not None:
            self.initial.setdefault("assistance_contract", preferred_contract.id)
            self.initial.setdefault("covered_by_contract", True)
            preferred_supplier = preferred_contract.supplier
        if preferred_supplier is not None:
            self.initial.setdefault("supplier", preferred_supplier.id)

    def _maintenance_rule_label(self, rule: MaintenanceRule, effective_rule_map: dict[int, dict]) -> str:
        row = effective_rule_map.get(rule.id)
        if row is None:
            return str(rule)
        template = row["effective_intervention_template"]
        threshold_label = row.get("effective_threshold_label") or rule.get_threshold_type_display()
        warning_days = int(row.get("effective_warning_days") or 0)
        return (
            f"{template.label} - {row['effective_threshold_value']} {threshold_label.lower()} "
            f"(warning {warning_days} gg)"
        )

    def build_rule_suggestion_map(self) -> dict[str, dict[str, str]]:
        payload: dict[str, dict[str, str]] = {}
        for rule in self.fields["maintenance_rule"].queryset:
            row = self.effective_rule_map.get(rule.id)
            template = row["effective_intervention_template"] if row is not None else rule.intervention_template
            template_description = (getattr(template, "description", "") or "").strip()
            effective_notes = (str(row.get("effective_notes") or "").strip() if row is not None else "")
            description_parts: list[str] = []
            if template_description:
                description_parts.append(template_description)
            if effective_notes and effective_notes not in description_parts:
                description_parts.append(effective_notes)
            payload[str(rule.id)] = {
                "title": (getattr(template, "label", "") or "").strip(),
                "description": "\n\n".join(description_parts).strip(),
                "template_label": (getattr(template, "label", "") or "").strip(),
            }
        return payload

    def build_contract_suggestion_map(self) -> dict[str, dict[str, str]]:
        return {
            str(contract.id): {
                "supplier_id": str(contract.supplier_id or ""),
                "supplier_label": str(contract.supplier) if contract.supplier_id else "",
                "contract_label": (contract.title or contract.code or "").strip(),
            }
            for contract in self.fields["assistance_contract"].queryset
        }

    def clean(self):
        cleaned_data = super().clean()
        verification = cleaned_data.get("periodic_verification")
        maintenance_rule = cleaned_data.get("maintenance_rule")
        assistance_contract = cleaned_data.get("assistance_contract")
        supplier_name = " ".join((cleaned_data.get("supplier_name") or "").split())
        # Ditta gia' scelta per id (campo nascosto proposto da piano o contratto,
        # oppure client che non conoscono ancora la ditta per nome).
        supplier_by_id = cleaned_data.get("supplier")
        mode = cleaned_data.get("execution_mode")
        if not mode:
            # Chi non manda la scelta Interno/Esterno: la si deduce dai dati.
            external_hint = bool(
                supplier_name
                or supplier_by_id
                or assistance_contract
                or (verification is not None and verification.supplier_id)
            )
            mode = WorkOrder.EXECUTION_EXTERNAL if external_hint else WorkOrder.EXECUTION_INTERNAL
        cleaned_data["execution_mode"] = mode
        supplier = None
        self.pending_supplier_name = ""
        if cleaned_data.get("covered_by_contract") and assistance_contract is None:
            self.add_error("covered_by_contract", "Seleziona un contratto per indicare la copertura.")
        if mode == WorkOrder.EXECUTION_INTERNAL:
            # Interno: niente ditta terza né contratto di assistenza.
            assistance_contract = None
            cleaned_data["assistance_contract"] = None
            cleaned_data["covered_by_contract"] = False
        elif not supplier_name:
            supplier = supplier_by_id
        else:
            supplier = (
                Fornitore.objects.filter(ragione_sociale__iexact=supplier_name).order_by("-is_active", "id").first()
            )
            if supplier is None:
                if assistance_contract is not None:
                    self.add_error("supplier_name", "Il contratto selezionato appartiene a un'altra ditta.")
                else:
                    self.pending_supplier_name = supplier_name
        supplier, covered_by_contract = _validate_workorder_relations(
            asset=self.asset,
            verification=verification,
            maintenance_rule=maintenance_rule,
            supplier=supplier,
            assistance_contract=assistance_contract,
            add_error=self.add_error,
            keep_existing_coverage=bool(cleaned_data.get("covered_by_contract")),
        )
        if mode == WorkOrder.EXECUTION_INTERNAL:
            supplier = None
            covered_by_contract = False
        elif supplier is None and not self.pending_supplier_name:
            self.add_error("supplier_name", "Indica la ditta esterna che esegue l'intervento.")
        cleaned_data["supplier"] = supplier
        cleaned_data["covered_by_contract"] = covered_by_contract
        # In creazione il workorder parte sempre aperto, anche se il client
        # prova a forzare uno stato finale via POST.
        if not self.is_edit:
            cleaned_data["status"] = WorkOrder.STATUS_OPEN
        return cleaned_data


class WorkOrderCloseForm(forms.Form):
    # Lo stato non si chiede piu' a parte: lo decide l'esito (``ESITO_CANCELED``
    # annulla). Resta nel POST per compatibilita' con chi lo manda esplicito.
    status = forms.ChoiceField(
        choices=[
            (WorkOrder.STATUS_DONE, "Chiusa"),
            (WorkOrder.STATUS_CANCELED, "Annullata"),
        ],
        initial=WorkOrder.STATUS_DONE,
        required=False,
        label="Esito finale",
        widget=forms.HiddenInput(),
    )
    closed_at = forms.DateTimeField(
        required=False,
        label="Data e ora chiusura",
        input_formats=["%Y-%m-%dT%H:%M"],
        widget=forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"}),
    )
    ESITO_CANCELED = "CANCELED"
    esito = forms.ChoiceField(
        choices=list(WorkOrder.OUTCOME_CHOICES) + [(ESITO_CANCELED, "Non eseguito, annulla l'intervento")],
        required=False,
        label="Com'è andata?",
        widget=forms.RadioSelect,
    )
    follow_up_date = forms.DateField(
        required=False,
        label="Data dell'intervento di verifica",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )
    execution_days = forms.CharField(required=False, widget=forms.HiddenInput())
    resolution = forms.CharField(
        required=False, widget=forms.Textarea(attrs={"rows": 4}), label="Cosa è stato fatto"
    )
    failure_cause = forms.ChoiceField(
        choices=[("", "Non specificata")] + list(WorkOrder.FAILURE_CAUSE_CHOICES),
        required=False,
        label="Causa del guasto",
    )
    intervention_duration_hours = forms.IntegerField(required=False, min_value=0, label="Ore")
    intervention_duration_remainder = forms.IntegerField(required=False, min_value=0, max_value=59, label="Minuti")
    intervention_duration_minutes = forms.IntegerField(required=False, min_value=0, widget=forms.HiddenInput())
    downtime_hours = forms.IntegerField(required=False, min_value=0, label="Ore")
    downtime_remainder = forms.IntegerField(required=False, min_value=0, max_value=59, label="Minuti")
    downtime_minutes = forms.IntegerField(required=False, min_value=0, widget=forms.HiddenInput())
    labor_cost_eur = forms.DecimalField(
        required=False,
        min_value=0,
        max_digits=10,
        decimal_places=2,
        label="Costo manodopera (EUR)",
    )
    materials_cost_eur = forms.DecimalField(
        required=False,
        min_value=0,
        max_digits=10,
        decimal_places=2,
        label="Costo materiali (EUR)",
    )
    cost_eur = forms.DecimalField(
        required=False,
        min_value=0,
        max_digits=10,
        decimal_places=2,
        label="Costo totale override (EUR)",
    )
    assigned_to = forms.ModelChoiceField(required=False, queryset=None, label="Assegnato a")
    executed_by = forms.ModelChoiceField(required=False, queryset=None, label="Eseguito da")
    claim_on_close = forms.BooleanField(
        required=False,
        initial=True,
        label="Intesta a me questo intervento",
    )
    assistance_contract = forms.ModelChoiceField(required=False, queryset=AssistanceContract.objects.none(), label="Contratto assistenza")
    covered_by_contract = forms.BooleanField(required=False, label="Coperto da contratto")
    log_note = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}), label="Nota di chiusura")
    failure_problem = forms.ModelChoiceField(required=False, queryset=None, label="Problema", empty_label="Non specificato")
    failure_cause_code = forms.ModelChoiceField(required=False, queryset=None, label="Causa", empty_label="Non specificata")
    failure_remedy = forms.ModelChoiceField(required=False, queryset=None, label="Rimedio", empty_label="Non specificato")

    def __init__(self, *args, **kwargs):
        self.asset = kwargs.pop("asset", None)
        self.workorder = kwargs.pop("workorder", None)
        # Ticket collegato ancora aperto E gestibile da chi chiude: solo allora la
        # pagina avvisa che con esito «Risolto» si chiude anche lui.
        self.resolvable_ticket = kwargs.pop("resolvable_ticket", None)
        super().__init__(*args, **kwargs)
        self.altri_odl_aperti = False
        if self.resolvable_ticket is not None and self.workorder is not None:
            from .services.workorder_close import altri_interventi_aperti

            self.altri_odl_aperti = altri_interventi_aperti(self.workorder)
        # Codici guasto: globali + categoria dell'asset e sue antenate.
        from .models import FailureCode
        from .services.failure_codes import codes_for_category

        category = getattr(self.asset, "asset_category", None)
        for field_name, kind in (
            ("failure_problem", FailureCode.KIND_PROBLEM),
            ("failure_cause_code", FailureCode.KIND_CAUSE),
            ("failure_remedy", FailureCode.KIND_REMEDY),
        ):
            current = getattr(self.workorder, f"{field_name}_id", None)
            self.fields[field_name].queryset = codes_for_category(kind, category, include_ids=[current])
        current_contract_id = getattr(self.workorder, "assistance_contract_id", None)
        contract_rows = get_applicable_assistance_contracts(self.asset) if self.asset is not None else []
        contract_ids = [contract.id for contract in contract_rows]
        contract_qs = AssistanceContract.objects.none()
        if contract_ids:
            contract_qs = AssistanceContract.objects.select_related("supplier", "asset", "asset_category").filter(
                pk__in=contract_ids
            )
        if current_contract_id:
            contract_qs = AssistanceContract.objects.select_related("supplier", "asset", "asset_category").filter(
                Q(pk=current_contract_id) | Q(pk__in=contract_qs.values("pk"))
            )
        self.fields["assistance_contract"].queryset = contract_qs.order_by("supplier__ragione_sociale", "title", "id")
        self.fields["assistance_contract"].help_text = "Opzionale: collega la chiusura a un contratto assistenza."
        self.fields["covered_by_contract"].help_text = "Disponibile solo con un contratto selezionato."
        from django.contrib.auth import get_user_model
        User = get_user_model()
        current_assigned_id = getattr(self.workorder, "assigned_to_id", None)
        current_executed_id = getattr(self.workorder, "executed_by_id", None)
        # In forza, COGNOME NOME; assegnato ed esecutore già salvati restano scelti.
        user_qs = (
            _utenti_in_forza(User.objects.all())
            | User.objects.filter(pk__in=[pk for pk in (current_assigned_id, current_executed_id) if pk])
        ).order_by("first_name", "last_name", "username")
        self.fields["assigned_to"].queryset = user_qs
        self.fields["assigned_to"].label_from_instance = user_display_label
        self.fields["assigned_to"].help_text = "Manutentore assegnato all'intervento."
        self.fields["executed_by"].queryset = user_qs
        self.fields["executed_by"].label_from_instance = user_display_label
        self.fields["executed_by"].help_text = "Chi ha fisicamente eseguito il lavoro."
        # La coda della manutenzione e' condivisa: gli interventi non sono di nessuno
        # finche' qualcuno non li chiude. La casella compare solo quando serve davvero,
        # cioe' quando l'intervento non ha ancora un assegnatario.
        if getattr(self.workorder, "assigned_to_id", None):
            del self.fields["claim_on_close"]
        else:
            self.fields["claim_on_close"].help_text = (
                "L'intervento non risulta assegnato a nessuno: chiudendolo diventa tuo, "
                "così lo storico dice chi ci è andato. Togli la spunta se stai "
                "registrando il lavoro di un altro."
            )
        self.fields["cost_eur"].help_text = "Opzionale: se compilato sostituisce la somma manodopera + materiali."
        if not self.is_bound:
            close_value = getattr(self.workorder, "closed_at", None) or timezone.now()
            self.initial.setdefault("closed_at", timezone.localtime(close_value).strftime("%Y-%m-%dT%H:%M"))
            duration = int(self.initial.get("intervention_duration_minutes") or 0)
            downtime = int(self.initial.get("downtime_minutes") or 0)
            self.initial.setdefault("intervention_duration_hours", duration // 60)
            self.initial.setdefault("intervention_duration_remainder", duration % 60)
            self.initial.setdefault("downtime_hours", downtime // 60)
            self.initial.setdefault("downtime_remainder", downtime % 60)
            if not self.initial.get("execution_days"):
                existing_days = []
                if self.workorder is not None and self.workorder.pk:
                    existing_days = list(
                        self.workorder.execution_days.order_by("execution_date").values_list("execution_date", flat=True)
                    )
                self.initial["execution_days"] = ",".join(day.isoformat() for day in existing_days)
        _attach_input_css(self)
        self.fields["covered_by_contract"].widget.attrs["class"] = ""

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("esito") == self.ESITO_CANCELED:
            cleaned_data["status"] = WorkOrder.STATUS_CANCELED
            cleaned_data["esito"] = ""
        status = cleaned_data.get("status") or WorkOrder.STATUS_DONE
        cleaned_data["status"] = status
        resolution = (cleaned_data.get("resolution") or "").strip()
        if status == WorkOrder.STATUS_DONE and not resolution:
            self.add_error("resolution", "Scrivi cosa è stato fatto prima di chiudere l'intervento.")

        closed_at = cleaned_data.get("closed_at") or timezone.now()
        cleaned_data["closed_at"] = closed_at
        if closed_at and closed_at > timezone.now() + timedelta(minutes=5):
            self.add_error("closed_at", "La chiusura non puo essere registrata nel futuro.")

        esito = cleaned_data.get("esito")
        if status == WorkOrder.STATUS_DONE:
            if not esito:
                self.add_error("esito", "Seleziona l'esito dell'intervento.")
            elif esito == WorkOrder.OUTCOME_RESOLVED_TEMP:
                follow_up_date = cleaned_data.get("follow_up_date")
                if not follow_up_date:
                    self.add_error("follow_up_date", "Indica la data dell'intervento di verifica.")
                elif follow_up_date < timezone.localtime(closed_at).date():
                    self.add_error("follow_up_date", "La data dell'intervento di verifica non puo essere precedente alla chiusura.")

        raw_days = str(cleaned_data.get("execution_days") or "")
        execution_days = []
        for raw_day in raw_days.split(","):
            raw_day = raw_day.strip()
            if not raw_day:
                continue
            try:
                execution_day = date.fromisoformat(raw_day)
            except ValueError:
                self.add_error("execution_days", "Una delle date di esecuzione non e valida.")
                continue
            if execution_day not in execution_days:
                execution_days.append(execution_day)
        execution_days.sort()
        if closed_at:
            closure_day = timezone.localtime(closed_at).date()
            if any(day > closure_day for day in execution_days):
                self.add_error("execution_days", "I giorni di esecuzione non possono essere successivi alla chiusura.")
        cleaned_data["execution_days_list"] = execution_days

        duration_hours = int(cleaned_data.get("intervention_duration_hours") or 0)
        duration_remainder = int(cleaned_data.get("intervention_duration_remainder") or 0)
        if duration_hours or duration_remainder:
            cleaned_data["intervention_duration_minutes"] = duration_hours * 60 + duration_remainder
        else:
            cleaned_data["intervention_duration_minutes"] = int(cleaned_data.get("intervention_duration_minutes") or 0)

        downtime_hours = int(cleaned_data.get("downtime_hours") or 0)
        downtime_remainder = int(cleaned_data.get("downtime_remainder") or 0)
        if downtime_hours or downtime_remainder:
            cleaned_data["downtime_minutes"] = downtime_hours * 60 + downtime_remainder
        else:
            cleaned_data["downtime_minutes"] = int(cleaned_data.get("downtime_minutes") or 0)

        assistance_contract = cleaned_data.get("assistance_contract")
        if cleaned_data.get("covered_by_contract") and assistance_contract is None:
            self.add_error("covered_by_contract", "Seleziona un contratto per indicare la copertura.")
        supplier, covered_by_contract = _validate_workorder_relations(
            asset=self.asset,
            verification=getattr(self.workorder, "periodic_verification", None),
            maintenance_rule=getattr(self.workorder, "maintenance_rule", None),
            supplier=getattr(self.workorder, "supplier", None),
            assistance_contract=assistance_contract,
            add_error=self.add_error,
            keep_existing_coverage=bool(cleaned_data.get("covered_by_contract")),
        )
        if supplier is not None and getattr(self.workorder, "supplier_id", None) is None:
            cleaned_data["resolved_supplier"] = supplier
        cleaned_data["covered_by_contract"] = covered_by_contract
        return cleaned_data
