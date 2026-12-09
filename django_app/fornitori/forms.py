from __future__ import annotations

from django import forms
from django.utils import timezone

from anagrafica.models import (
    Fornitore,
    FornitoreAsset,
    FornitoreDocumento,
    FornitoreOrdine,
    FornitoreValutazione,
)
from assets.models import Asset
from core.upload_mime import (
    UploadMimeValidationError,
    safe_filename,
    validate_extension_and_mime,
)
from core.upload_limits import DOCUMENT_MAX_BYTES
from core.upload_mime import VIDEO_MP4_MIMES


from .models import TecnicoFornitore  # noqa: E402
from .nomi import chiave_tecnico  # noqa: E402

FORNITORE_DOC_MAX_BYTES = DOCUMENT_MAX_BYTES
FORNITORE_DOC_EXTENSIONS = {
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".txt",
    ".mp4",
}
FORNITORE_DOC_MIMES = {
    *VIDEO_MP4_MIMES,
    "application/pdf",
    "image/png",
    "image/jpeg",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "text/plain",
    "application/octet-stream",
}


class TecnicoFornitoreForm(forms.ModelForm):
    class Meta:
        model = TecnicoFornitore
        fields = ["nome", "qualifica", "telefono", "email", "attestati_fino_al", "note", "attivo"]
        widgets = {
            "nome": forms.TextInput(attrs={"class": "ana-input"}),
            "qualifica": forms.TextInput(attrs={"class": "ana-input", "placeholder": "es. Elettricista"}),
            "telefono": forms.TextInput(attrs={"class": "ana-input"}),
            "email": forms.EmailInput(attrs={"class": "ana-input"}),
            # type=date vuole il valore in formato ISO, altrimenti il campo si riapre vuoto.
            "attestati_fino_al": forms.DateInput(format="%Y-%m-%d", attrs={"class": "ana-input", "type": "date"}),
            "note": forms.TextInput(attrs={"class": "ana-input"}),
        }

    def __init__(self, *args, fornitore=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fornitore = fornitore

    def clean_nome(self):
        nome = self.cleaned_data["nome"].strip()
        doppioni = TecnicoFornitore.objects.filter(fornitore=self.fornitore, chiave=chiave_tecnico(nome))
        if self.instance.pk:
            doppioni = doppioni.exclude(pk=self.instance.pk)
        if doppioni.exists():
            raise forms.ValidationError("Questo tecnico è già registrato per il fornitore.")
        return nome


class FornitoreForm(forms.ModelForm):
    class Meta:
        model = Fornitore
        fields = [
            "ragione_sociale", "piva", "codice_fiscale", "categoria",
            "telefono", "email", "pec", "website", "domini_email",
            "indirizzo", "citta", "cap", "provincia",
            "is_active", "accede_in_sede", "note",
        ]
        widgets = {
            "ragione_sociale": forms.TextInput(attrs={"class": "ana-input", "placeholder": "Ragione sociale *"}),
            "piva": forms.TextInput(attrs={"class": "ana-input", "maxlength": 11, "placeholder": "12345678901"}),
            "codice_fiscale": forms.TextInput(attrs={"class": "ana-input", "maxlength": 16}),
            "categoria": forms.Select(attrs={"class": "ana-input"}),
            "telefono": forms.TextInput(attrs={"class": "ana-input", "placeholder": "+39 ..."}),
            "email": forms.EmailInput(attrs={"class": "ana-input"}),
            "pec": forms.EmailInput(attrs={"class": "ana-input"}),
            "website": forms.URLInput(attrs={"class": "ana-input", "placeholder": "https://..."}),
            "domini_email": forms.TextInput(attrs={"class": "ana-input", "placeholder": "ditta.it, ditta-service.com"}),
            "indirizzo": forms.TextInput(attrs={"class": "ana-input"}),
            "citta": forms.TextInput(attrs={"class": "ana-input"}),
            "cap": forms.TextInput(attrs={"class": "ana-input", "maxlength": 5}),
            "provincia": forms.TextInput(attrs={"class": "ana-input", "maxlength": 2, "style": "text-transform:uppercase"}),
            "note": forms.Textarea(attrs={"class": "ana-input", "rows": 3}),
        }


class FornitoreDocumentoForm(forms.ModelForm):
    class Meta:
        model = FornitoreDocumento
        fields = ["nome", "tipo", "data_scadenza", "file", "note"]
        widgets = {
            "nome": forms.TextInput(attrs={"class": "ana-input", "placeholder": "Nome documento"}),
            "tipo": forms.Select(attrs={"class": "ana-input"}),
            "data_scadenza": forms.DateInput(attrs={"class": "ana-input", "type": "date"}, format="%Y-%m-%d"),
            "note": forms.TextInput(attrs={"class": "ana-input", "placeholder": "Note opzionali"}),
        }

    def clean_file(self):
        uploaded_file = self.cleaned_data.get("file")
        if not uploaded_file:
            return uploaded_file
        try:
            validate_extension_and_mime(
                uploaded_file,
                allowed_extensions=FORNITORE_DOC_EXTENSIONS,
                allowed_mimes=FORNITORE_DOC_MIMES,
                max_bytes=FORNITORE_DOC_MAX_BYTES,
                label=safe_filename(getattr(uploaded_file, "name", "")) or "Documento",
                allow_empty=False,
            )
        except UploadMimeValidationError as exc:
            raise forms.ValidationError(str(exc))
        return uploaded_file


class FornitoreOrdineForm(forms.ModelForm):
    class Meta:
        model = FornitoreOrdine
        fields = ["numero_ordine", "data_ordine", "importo", "stato", "descrizione", "note"]
        widgets = {
            "numero_ordine": forms.TextInput(attrs={"class": "ana-input", "placeholder": "N. ordine (opzionale)"}),
            "data_ordine": forms.DateInput(attrs={"class": "ana-input", "type": "date"}),
            "importo": forms.NumberInput(attrs={"class": "ana-input", "step": "0.01", "placeholder": "0.00"}),
            "stato": forms.Select(attrs={"class": "ana-input"}),
            "descrizione": forms.Textarea(attrs={"class": "ana-input", "rows": 2, "placeholder": "Descrizione..."}),
            "note": forms.TextInput(attrs={"class": "ana-input", "placeholder": "Note"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            self.initial.setdefault("data_ordine", timezone.localdate())


STAR_CHOICES = [(i, f"{'★' * i}{'☆' * (5 - i)}  ({i}/5)") for i in range(1, 6)]


class FornitoreValutazioneForm(forms.ModelForm):
    class Meta:
        model = FornitoreValutazione
        fields = ["data", "qualita", "puntualita", "comunicazione", "note"]
        widgets = {
            "data": forms.DateInput(attrs={"class": "ana-input", "type": "date"}),
            "qualita": forms.Select(choices=STAR_CHOICES, attrs={"class": "ana-input"}),
            "puntualita": forms.Select(choices=STAR_CHOICES, attrs={"class": "ana-input"}),
            "comunicazione": forms.Select(choices=STAR_CHOICES, attrs={"class": "ana-input"}),
            "note": forms.Textarea(attrs={"class": "ana-input", "rows": 2, "placeholder": "Note opzionali..."}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            self.initial.setdefault("data", timezone.localdate())


class FornitoreAssetForm(forms.ModelForm):
    class Meta:
        model = FornitoreAsset
        fields = ["asset", "tipo", "data_inizio", "data_fine", "note"]
        widgets = {
            "asset": forms.Select(attrs={"class": "ana-input"}),
            "tipo": forms.Select(attrs={"class": "ana-input"}),
            "data_inizio": forms.DateInput(attrs={"class": "ana-input", "type": "date"}),
            "data_fine": forms.DateInput(attrs={"class": "ana-input", "type": "date"}),
            "note": forms.TextInput(attrs={"class": "ana-input", "placeholder": "Note"}),
        }

    def __init__(self, *args, fornitore=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial.setdefault("data_inizio", timezone.localdate())
        if fornitore:
            already = FornitoreAsset.objects.filter(fornitore=fornitore).values_list("asset_id", flat=True)
            qs = Asset.objects.exclude(pk__in=already).order_by("name")
        else:
            qs = Asset.objects.order_by("name")
        self.fields["asset"].queryset = qs
        self.fields["asset"].label_from_instance = lambda obj: f"{obj.asset_tag} — {obj.name}"
