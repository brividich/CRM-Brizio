"""Form della sezione Manutenzione > Verifiche periodiche (impianti)."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django import forms
from django.db.models import Q
from django.utils import timezone

from anagrafica.models import Fornitore

from .upload_rules import clean_document_upload
from .models import (
    AssetCategory,
    PERIODIC_FREQUENCY_LABELS,
    Asset,
    PeriodicCheckCategory,
    PeriodicCheckIntakeConfig,
    PeriodicCheckItem,
    PeriodicCheckMeasureField,
    PeriodicCheckSession,
    PeriodicCheckSystem,
    PeriodicCheckSystemDocument,
    PeriodicCheckType,
    PlantLayout,
)

_DATE = {"type": "date"}


def _supplier_queryset():
    return Fornitore.objects.filter(is_active=True).order_by("ragione_sociale")


def _decimal(text: str):
    text = (text or "").strip().replace(",", ".")
    return Decimal(text) if text else None


def _num(value) -> str:
    return "" if value is None else f"{value.normalize():f}".replace(".", ",")


def _lines(text: str) -> list[str]:
    return [line.strip() for line in (text or "").splitlines() if line.strip()]


class PeriodicCheckSystemForm(forms.ModelForm):
    class Meta:
        model = PeriodicCheckSystem
        fields = ["name", "description", "asset", "asset_category", "assets", "piante", "sort_order", "is_active"]
        labels = {
            "name": "Impianto",
            "description": "Descrizione",
            "asset": "Asset principale",
            "asset_category": "Categoria di asset",
            "assets": "Altri asset dell'impianto",
            "piante": "Piante dell'impianto",
            "sort_order": "Ordine",
            "is_active": "Attivo",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["asset"].queryset = Asset.objects.order_by("asset_tag", "name")
        self.fields["asset"].required = False
        self.fields["asset"].widget.attrs["class"] = "js-searchable"
        self.fields["asset"].help_text = "Quello che compare nelle scadenze."
        self.fields["asset_category"].queryset = AssetCategory.objects.filter(is_active=True).order_by("label")
        self.fields["asset_category"].required = False
        self.fields["asset_category"].widget.attrs["class"] = "js-searchable"
        self.fields["asset_category"].help_text = "Tutti i suoi asset fanno parte dell'impianto, anche quelli nuovi."
        self.fields["assets"].queryset = Asset.objects.exclude(status=Asset.STATUS_RETIRED).order_by("asset_tag", "name")
        if self.instance.pk:
            self.fields["assets"].queryset = Asset.objects.filter(
                Q(pk__in=Asset.objects.exclude(status=Asset.STATUS_RETIRED).values("pk"))
                | Q(pk__in=self.instance.assets.values("pk"))
            ).order_by("asset_tag", "name")
        self.fields["assets"].required = False
        self.fields["assets"].widget.attrs["class"] = "js-searchable"
        self.fields["assets"].help_text = "Es. estintori, quadri, centraline: nella loro scheda compaiono le verifiche dell'impianto."
        self.fields["piante"].queryset = PlantLayout.objects.filter(is_active=True, base__isnull=False).order_by("category", "name")
        self.fields["piante"].required = False
        self.fields["piante"].widget.attrs["class"] = "js-searchable"
        self.fields["piante"].help_text = "Es. la pianta degli estintori: si apre dalla scheda dell'impianto."


class PeriodicCheckSystemDocumentForm(forms.ModelForm):
    class Meta:
        model = PeriodicCheckSystemDocument
        fields = ["title", "file", "issued_on", "expires_on"]
        labels = {"title": "Documento", "file": "File", "issued_on": "Data del documento", "expires_on": "Scade il"}
        widgets = {"issued_on": forms.DateInput(attrs=_DATE, format="%Y-%m-%d"),
                   "expires_on": forms.DateInput(attrs=_DATE, format="%Y-%m-%d")}
        help_texts = {"title": "Es. dichiarazione di conformità, progetto, denuncia, libretto."}

    def clean_file(self):
        return clean_document_upload(self.cleaned_data.get("file"), label="Documento")


class PeriodicCheckCategoryForm(forms.ModelForm):
    class Meta:
        model = PeriodicCheckCategory
        fields = ["name", "description", "color", "sort_order", "is_active"]
        labels = {
            "name": "Categoria",
            "description": "Descrizione",
            "color": "Colore",
            "sort_order": "Ordine",
            "is_active": "Attiva",
        }
        widgets = {"color": forms.RadioSelect}


class PeriodicCheckTypeForm(forms.ModelForm):
    frequency_months = forms.TypedChoiceField(
        label="Frequenza",
        coerce=int,
        choices=[(months, label) for months, label in PERIODIC_FREQUENCY_LABELS.items()],
    )
    items_text = forms.CharField(
        label="Voci da controllare / punti di misura",
        required=False,
        widget=forms.Textarea(attrs={"rows": 6}),
        help_text="Una per riga. Checklist: le voci (es. «Esame a vista»). Misure: i punti misurati (es. «Pacco 1 · Batteria 5»).",
    )
    fields_text = forms.CharField(
        label="Grandezze misurate",
        required=False,
        widget=forms.Textarea(attrs={"rows": 4, "placeholder": "Tensione fine prova | V | 11,5 |\nTempo di intervento | ms | | 300"}),
        help_text="Una per riga: nome | unita' | minimo | massimo. Soglie facoltative: un valore fuori soglia diventa un rilievo.",
    )

    class Meta:
        model = PeriodicCheckType
        fields = [
            "system", "category", "name", "reference_code", "method", "frequency_months", "warning_days",
            "supplier", "executor_label", "legal_reference", "administrative_deadline", "next_due_date",
            "archive_folder", "instructions", "point_categories", "sort_order", "is_active",
        ]
        labels = {
            "system": "Impianto",
            "category": "Categoria",
            "name": "Verifica",
            "reference_code": "Codice",
            "method": "Come si registra",
            "warning_days": "Preavviso (giorni)",
            "supplier": "Fornitore",
            "executor_label": "Esecutore (se non in anagrafica)",
            "legal_reference": "Riferimento normativo",
            "administrative_deadline": "Scadenza amministrativa che adempie",
            "next_due_date": "Prossima scadenza",
            "archive_folder": "Cartella d'archivio",
            "instructions": "Istruzioni",
            "point_categories": "Tipi di segnalazione sui punti",
            "sort_order": "Ordine",
            "is_active": "Attiva",
        }
        help_texts = {
            "next_due_date": "Si ricalcola da sola a ogni verifica registrata; qui si imposta la prima.",
            "administrative_deadline": (
                "Es. verifica SAT di un asset: registrando la verifica la scadenza si rinnova da sola, "
                "con la stessa data e i documenti della verifica."
            ),
            "archive_folder": "Solo riferimento: dove stavano i documenti prima del portale.",
            "category": "Per filtrare e raggruppare l'elenco (es. Antincendio, Elettrico).",
            "point_categories": "Uno per riga. Sul foglio il primo si segna con l'evidenziatore, il secondo con un cerchio a penna.",
        }
        widgets = {
            "next_due_date": forms.DateInput(attrs=_DATE, format="%Y-%m-%d"),
            "instructions": forms.Textarea(attrs={"rows": 3}),
            "point_categories": forms.Textarea(attrs={"rows": 2}),
            "method": forms.RadioSelect,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["system"].queryset = PeriodicCheckSystem.objects.filter(is_active=True)
        self.fields["category"].queryset = PeriodicCheckCategory.objects.filter(is_active=True)
        self.fields["category"].required = False
        from .models import AssetAdministrativeDeadline

        deadlines = AssetAdministrativeDeadline.objects.filter(is_active=True)
        if self.instance and self.instance.administrative_deadline_id:
            deadlines = AssetAdministrativeDeadline.objects.filter(
                Q(is_active=True) | Q(pk=self.instance.administrative_deadline_id)
            )
        field = self.fields["administrative_deadline"]
        field.required = False
        field.queryset = deadlines.select_related("asset").order_by("asset__asset_tag", "title", "due_date")
        field.label_from_instance = lambda d: f"{d.asset.asset_tag} · {d.title} (scade il {d.due_date:%d/%m/%Y})"
        field.empty_label = "Nessuna"
        field.widget.attrs["class"] = "js-searchable"
        self.fields["category"].empty_label = "Nessuna categoria"
        self.fields["supplier"].queryset = _supplier_queryset()
        self.fields["supplier"].required = False
        if self.instance.pk:
            self.fields["items_text"].initial = "\n".join(
                self.instance.items.filter(is_active=True).values_list("label", flat=True)
            )
            self.fields["fields_text"].initial = "\n".join(
                " | ".join([f.label, f.unit, _num(f.min_value), _num(f.max_value)])
                for f in self.instance.measure_fields.filter(is_active=True)
            )

    def clean_fields_text(self):
        parsed = []
        for number, line in enumerate(_lines(self.cleaned_data.get("fields_text", "")), start=1):
            parts = [p.strip() for p in line.split("|")] + ["", "", ""]
            label, unit, low, high = parts[:4]
            if not label:
                raise forms.ValidationError(f"Riga {number}: manca il nome della grandezza.")
            try:
                low_value, high_value = _decimal(low), _decimal(high)
            except (InvalidOperation, ValueError):
                raise forms.ValidationError(f"Riga {number}: minimo e massimo devono essere numeri (es. 11,5).")
            if low_value is not None and high_value is not None and low_value > high_value:
                raise forms.ValidationError(f"Riga {number}: il minimo e' maggiore del massimo.")
            parsed.append((label[:80], unit[:15], low_value, high_value))
        return parsed

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("method") == PeriodicCheckType.METHOD_MEASURES and not cleaned.get("fields_text"):
            self.add_error("fields_text", "Per una verifica a misure indica almeno una grandezza.")
        return cleaned

    def save_measure_fields(self, check_type: PeriodicCheckType) -> None:
        """Allinea le grandezze al testo, per nome: quelle tolte si spengono (i valori passati restano)."""
        existing = {f.label: f for f in check_type.measure_fields.all()}
        for index, (label, unit, low, high) in enumerate(self.cleaned_data.get("fields_text") or []):
            field = existing.pop(label, None) or PeriodicCheckMeasureField(check_type=check_type, label=label)
            field.unit, field.min_value, field.max_value = unit, low, high
            field.sort_order, field.is_active = (index + 1) * 10, True
            field.save()
        for field in existing.values():
            if field.is_active:
                field.is_active = False
                field.save(update_fields=["is_active"])

    def save_items(self, check_type: PeriodicCheckType) -> None:
        """Allinea le voci al testo: le voci tolte si spengono (gli esiti passati restano)."""
        wanted = _lines(self.cleaned_data.get("items_text", ""))
        existing = {item.label: item for item in check_type.items.all()}
        for index, label in enumerate(wanted):
            item = existing.pop(label, None)
            if item is None:
                PeriodicCheckItem.objects.create(check_type=check_type, label=label[:200], sort_order=(index + 1) * 10)
            else:
                item.sort_order = (index + 1) * 10
                item.is_active = True
                item.save(update_fields=["sort_order", "is_active"])
        for item in existing.values():
            if item.is_active:
                item.is_active = False
                item.save(update_fields=["is_active"])


class PeriodicCheckRegisterForm(forms.Form):
    performed_on = forms.DateField(label="Data della verifica", widget=forms.DateInput(attrs=_DATE, format="%Y-%m-%d"))
    outcome = forms.ChoiceField(
        label="Esito",
        choices=[c for c in PeriodicCheckSession.OUTCOME_CHOICES if c[0] != PeriodicCheckSession.OUTCOME_ARCHIVE],
        widget=forms.RadioSelect,
        initial=PeriodicCheckSession.OUTCOME_OK,
    )
    technician = forms.CharField(label="Tecnico", max_length=120, required=False)
    supplier = forms.ModelChoiceField(label="Fornitore", queryset=Fornitore.objects.none(), required=False)
    remarks_text = forms.CharField(
        label="Rilievi / prescrizioni",
        required=False,
        widget=forms.Textarea(attrs={"rows": 4}),
        help_text="Uno per riga: ogni rilievo resta segnalato sulla verifica.",
    )
    notes = forms.CharField(label="Note", required=False, widget=forms.Textarea(attrs={"rows": 3}))
    next_due_date = forms.DateField(
        label="Prossima scadenza",
        required=False,
        widget=forms.DateInput(attrs=_DATE, format="%Y-%m-%d"),
        help_text="Vuota = calcolata dalla frequenza. Compilala se il verbale indica una data diversa.",
    )
    deadlines = forms.ModelMultipleChoiceField(
        label="Scadenze amministrative da chiudere e rinnovare",
        queryset=None,
        required=False,
        help_text=(
            "Ognuna registra l'esecuzione con la data e i documenti della verifica e passa alla prossima data: "
            "la sua periodicità, altrimenti quella della verifica. Senza periodicità si chiude."
        ),
    )
    plan_deadlines = forms.ModelMultipleChoiceField(
        label="Adempimenti nei piani da registrare insieme",
        queryset=None,
        required=False,
        help_text="Si registrano con la data e i documenti di questa verifica; la prossima scadenza la calcola il piano.",
    )

    def __init__(self, *args, check_type: PeriodicCheckType, **kwargs):
        super().__init__(*args, **kwargs)
        self.check_type = check_type
        self.fields["supplier"].queryset = _supplier_queryset()
        from django.db.models import Case, IntegerField, Value, When

        from .models import AssetAdministrativeDeadline

        asset_id = check_type.system.asset_id if check_type.system_id else None
        field = self.fields["deadlines"]
        # Prima quelle dell'asset dell'impianto, poi le altre per asset.
        field.queryset = AssetAdministrativeDeadline.objects.filter(is_active=True).select_related("asset").annotate(
            _prima=Case(When(asset_id=asset_id, then=Value(0)), default=Value(1), output_field=IntegerField())
        ).order_by("_prima", "asset__asset_tag", "due_date", "title")
        field.label_from_instance = lambda d: f"{d.asset.asset_tag} · {d.title} (scade il {d.due_date:%d/%m/%Y})"
        field.widget.attrs["class"] = "js-searchable"
        from .models import MaintenanceInterventionTemplate, MaintenancePlanAssignment

        piani = self.fields["plan_deadlines"]
        piani.queryset = MaintenancePlanAssignment.objects.filter(
            plan__maintenance_type=MaintenanceInterventionTemplate.TYPE_ADMINISTRATIVE, plan__is_active=True,
            target_type=MaintenancePlanAssignment.TARGET_ASSET, is_active=True, is_excluded=False,
        ).select_related("asset", "plan").annotate(
            _prima=Case(When(asset_id=asset_id, then=Value(0)), default=Value(1), output_field=IntegerField())
        ).order_by("_prima", "asset__asset_tag", "plan__label")
        piani.label_from_instance = lambda a: f"{a.asset.asset_tag} · {a.plan.label}"
        piani.widget.attrs["class"] = "js-searchable"
        if not self.is_bound and check_type.administrative_deadline_id:
            field.initial = [check_type.administrative_deadline_id]
        if not self.is_bound:
            self.fields["performed_on"].initial = timezone.localdate()
            if check_type.supplier_id:
                self.fields["supplier"].initial = check_type.supplier_id

    def clean(self):
        cleaned = super().clean()
        performed_on = cleaned.get("performed_on")
        next_due = cleaned.get("next_due_date")
        if performed_on and next_due and next_due <= performed_on:
            self.add_error("next_due_date", "La prossima scadenza deve essere dopo la data della verifica.")
        return cleaned

    @property
    def remarks(self) -> list[str]:
        return _lines(self.cleaned_data.get("remarks_text", ""))


class PeriodicCheckSessionEditForm(forms.Form):
    """Correzione dei dati di una verifica gia' registrata (esiti e allegati restano)."""

    performed_on = forms.DateField(label="Data della verifica", widget=forms.DateInput(attrs=_DATE, format="%Y-%m-%d"))
    outcome = forms.ChoiceField(label="Esito", choices=PeriodicCheckSession.OUTCOME_CHOICES)
    technician = forms.CharField(label="Tecnico", max_length=120, required=False)
    supplier = forms.ModelChoiceField(label="Fornitore", queryset=Fornitore.objects.none(), required=False)
    notes = forms.CharField(label="Note", required=False, widget=forms.Textarea(attrs={"rows": 3}))
    next_due_date = forms.DateField(
        label="Prossima scadenza",
        required=False,
        widget=forms.DateInput(attrs=_DATE, format="%Y-%m-%d"),
        help_text="Vuota = calcolata dalla frequenza.",
    )

    def __init__(self, *args, session: PeriodicCheckSession, **kwargs):
        if not args or args[0] is None:
            kwargs.setdefault("initial", {
                "performed_on": session.performed_on,
                "outcome": session.outcome,
                "technician": session.technician,
                "supplier": session.supplier_id,
                "notes": session.notes,
                "next_due_date": session.next_due_date,
            })
        super().__init__(*args, **kwargs)
        self.fields["supplier"].queryset = _supplier_queryset()

    def clean(self):
        cleaned = super().clean()
        performed_on = cleaned.get("performed_on")
        next_due = cleaned.get("next_due_date")
        if performed_on and next_due and next_due <= performed_on:
            self.add_error("next_due_date", "La prossima scadenza deve essere dopo la data della verifica.")
        return cleaned


class PeriodicCheckIntakeConfigForm(forms.ModelForm):
    class Meta:
        model = PeriodicCheckIntakeConfig
        fields = ["attiva", "cartella", "sposta_elaborati", "max_file_per_giro"]
        labels = {
            "attiva": "Leggi la cartella in automatico (ogni 2 minuti)",
            "cartella": "Cartella di rete dello scanner",
            "sposta_elaborati": "Sposta i file letti in «elaborati» e gli altri in «errori»",
            "max_file_per_giro": "File al massimo per passaggio",
        }
