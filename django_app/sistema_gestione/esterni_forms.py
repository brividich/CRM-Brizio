"""Form di certificazioni e audit esterni."""
from __future__ import annotations

from datetime import date

from django import forms
from django.contrib.auth import get_user_model

from core.upload_limits import DOCUMENT_MAX_BYTES
from core.upload_mime import UploadMimeValidationError, validate_extension_and_mime

from .models import AuditDocumento, AuditEsterno, Certificazione
from .services.audit_esterni import CLASSIFICAZIONI

_DATA = {"type": "date"}


class CertificazioneForm(forms.ModelForm):
    class Meta:
        model = Certificazione
        fields = ["norma", "descrizione", "ente", "numero", "campo_applicazione", "emesso_il", "scade_il",
                  "prossima_sorveglianza", "attiva", "note", "qualifiche_richieste"]
        widgets = {
            "emesso_il": forms.DateInput(attrs=_DATA, format="%Y-%m-%d"),
            "scade_il": forms.DateInput(attrs=_DATA, format="%Y-%m-%d"),
            "prossima_sorveglianza": forms.DateInput(attrs=_DATA, format="%Y-%m-%d"),
            "campo_applicazione": forms.Textarea(attrs={"rows": 3}),
            "note": forms.Textarea(attrs={"rows": 2}),
        }
        labels = {"attiva": "Certificato in vigore"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from django.db.models import Q

        from anagrafica.models import TipoQualifica

        campo = self.fields["qualifiche_richieste"]
        gia = list(self.instance.qualifiche_richieste.values_list("pk", flat=True)) if self.instance.pk else []
        campo.queryset = TipoQualifica.objects.filter(Q(is_active=True) | Q(pk__in=gia)).order_by("nome")
        campo.widget = forms.CheckboxSelectMultiple(choices=campo.choices)

    def clean(self):
        dati = super().clean()
        if dati.get("norma") == "ALTRO" and not (dati.get("descrizione") or "").strip():
            self.add_error("descrizione", "Indica di quale certificazione o qualifica si tratta.")
        emesso, scade = dati.get("emesso_il"), dati.get("scade_il")
        if emesso and scade and scade <= emesso:
            self.add_error("scade_il", "La scadenza deve seguire l'emissione.")
        return dati


class AuditEsternoForm(forms.ModelForm):
    NORMA_OBBLIGATORIA = True
    mese_previsto = forms.CharField(
        label="oppure mese previsto", required=False, widget=forms.TextInput(attrs={"type": "month"}),
        help_text="Se il giorno non è ancora fissato. Con «Dal» compilato non serve.")
    motivo_spostamento = forms.CharField(
        label="Motivo dello spostamento", max_length=500, required=False,
        help_text="Obbligatorio se cambi la data o il mese già previsti: resta nello storico.")

    class Meta:
        model = AuditEsterno
        fields = ["tipo", "certificazione", "ente", "data_inizio", "data_fine", "ricorrenza_mesi", "en9100", "iso45001", "iso14001",
                  "iso27001", "pdr125", "altre_norme", "auditor", "ambito", "stato", "esito", "risposta_entro",
                  "sintesi"]
        widgets = {
            "data_inizio": forms.DateInput(attrs=_DATA, format="%Y-%m-%d"),
            "data_fine": forms.DateInput(attrs=_DATA, format="%Y-%m-%d"),
            "risposta_entro": forms.DateInput(attrs=_DATA, format="%Y-%m-%d"),
            "ambito": forms.Textarea(attrs={"rows": 3}),
            "sintesi": forms.Textarea(attrs={"rows": 4}),
        }
        labels = {"certificazione": "Certificato interessato", "stato": "Stato", "esito": "Esito dell'ente"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["tipo"].choices = [c for c in self.fields["tipo"].choices if c[0] != AuditEsterno.TIPO_SELF]
        self.fields["certificazione"].queryset = Certificazione.objects.order_by("-attiva", "norma")
        self.fields["certificazione"].required = False
        self.fields["data_inizio"].required = False
        self.fields["ricorrenza_mesi"].choices = [("", "Non si ripete"), *AuditEsterno.RICORRENZA_CHOICES]
        self.spostamento = None
        self._prima = None
        if self.instance.pk:
            self._prima = (self.instance.data_inizio, self.instance.data_da_definire)
            if self.instance.data_da_definire:
                self.initial["mese_previsto"] = f"{self.instance.data_inizio:%Y-%m}"
                self.initial["data_inizio"] = None
        if not self.instance.pk or self.instance.stato != AuditEsterno.STATO_PIANIFICATO:
            del self.fields["motivo_spostamento"]
        # La chiusura passa dal pulsante «Chiudi l'audit», che controlla esito, rapporto e NC aperte.
        self.fields["stato"].choices = [c for c in AuditEsterno.STATO_CHOICES if c[0] != AuditEsterno.STATO_CHIUSO]
        if self.instance.pk and self.instance.stato == AuditEsterno.STATO_CHIUSO:
            self.fields["stato"].choices = AuditEsterno.STATO_CHOICES
            self.fields["stato"].disabled = True

    def clean(self):
        dati = super().clean()
        self._periodo(dati)
        inizio, fine = dati.get("data_inizio"), dati.get("data_fine")
        if inizio and fine and fine < inizio:
            self.add_error("data_fine", "La fine non può precedere l'inizio.")
        if self.NORMA_OBBLIGATORIA and not any(dati.get(c) for c in ("en9100", "iso45001", "iso14001", "iso27001", "pdr125")) \
                and not (dati.get("altre_norme") or "").strip():
            self.add_error("altre_norme", "Indica almeno una norma o un requisito verificato.")
        return dati

    def _periodo(self, dati):
        """Giorno preciso o solo il mese; uno spostamento di un audit pianificato chiede il motivo."""
        if "data_inizio" in self.errors:
            return
        da_definire = False
        if not dati.get("data_inizio"):
            mese = (dati.get("mese_previsto") or "").strip()
            if not mese:
                self.add_error("data_inizio", "Indica la data oppure il mese previsto.")
                return
            try:
                dati["data_inizio"] = date.fromisoformat(f"{mese}-01")
            except ValueError:
                self.add_error("mese_previsto", "Mese non valido: usa il formato AAAA-MM.")
                return
            da_definire = True
            if dati.get("data_fine"):
                self.add_error("data_fine", "Con il solo mese previsto la fine non si indica.")
            if dati.get("stato") != AuditEsterno.STATO_PIANIFICATO:
                self.add_error("data_inizio", "Per un audit svolto serve la data.")
        dati["data_da_definire"] = da_definire
        self.instance.data_da_definire = da_definire
        if "motivo_spostamento" not in self.fields:
            return
        prima, prima_da_definire = self._prima
        dopo = dati["data_inizio"]
        stesso_mese = (prima.year, prima.month) == (dopo.year, dopo.month)
        # Fissare il giorno nel mese già previsto non è uno spostamento.
        if (prima, prima_da_definire) == (dopo, da_definire) or (prima_da_definire and stesso_mese):
            return
        motivo = (dati.get("motivo_spostamento") or "").strip()
        if not motivo:
            self.add_error("motivo_spostamento", "Indica perché l'audit si sposta.")
            return
        self.spostamento = {"da_data": prima, "da_definire": prima_da_definire, "a_data": dopo,
                            "a_definire": da_definire, "motivo": motivo}


class AuditSelfForm(AuditEsternoForm):
    """Self Audit LPT: stesso calendario e stessi spostamenti, senza certificato, ente ed esito dell'ente."""

    NORMA_OBBLIGATORIA = False

    class Meta(AuditEsternoForm.Meta):
        labels = {"auditor": "Auditor del verbale", "altre_norme": "Requisiti verificati", "sintesi": "Sintesi",
                  "ambito": "Ambito e attività verificate", "stato": "Stato"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for nome in ("tipo", "certificazione", "ente", "esito", "risposta_entro"):
            del self.fields[nome]
        self.instance.tipo = AuditEsterno.TIPO_SELF
        self.instance.ente = "LPT"


class RilievoEsternoForm(forms.Form):
    classificazione = forms.ChoiceField(label="Classificazione", choices=CLASSIFICAZIONI)
    descrizione = forms.CharField(label="Rilievo come scritto dall'ente", widget=forms.Textarea(attrs={"rows": 3}))
    rif_norma = forms.CharField(label="Requisito / paragrafo", max_length=200, required=False)
    processo = forms.CharField(label="Processo / area", max_length=200, required=False,
                               help_text="Scegli dal catalogo processi: il rilievo pesa sulla priorità degli audit interni.",
                               widget=forms.TextInput(attrs={"list": "processi-catalogo", "autocomplete": "off"}))
    data_richiesta = forms.DateField(label="Chiusura richiesta entro", required=False,
                                     widget=forms.DateInput(attrs=_DATA, format="%Y-%m-%d"))
    responsabile = forms.ModelChoiceField(label="Responsabile", queryset=None, required=False)

    def __init__(self, *args, audit=None, **kwargs):
        super().__init__(*args, **kwargs)
        from .services.regole_car import per_ente

        self.regola = per_ente(audit.ente) if audit else None
        if audit and audit.is_self:
            self.fields["descrizione"].label = "Rilievo come scritto nel verbale"
            self.fields["processo"].help_text = "Scegli dal catalogo processi."
        campo = self.fields["responsabile"]
        from core.persone_tendine import imposta_tendina_persone, utenti_in_forza

        # In forza, COGNOME NOME (first_name = cognome); il valore iniziale resta.
        iniziale = self.initial.get("responsabile")
        imposta_tendina_persone(
            campo, utenti_in_forza(get_user_model().objects.all()), tieni=[getattr(iniziale, "pk", iniziale)]
        )

    def clean(self):
        dati = super().clean()
        gravita = {"NC_MAGGIORE": "MAGGIORE", "NC_MINORE": "MINORE"}.get(dati.get("classificazione"))
        if gravita and self.regola and self.regola.apre_da_sola(gravita) and not dati.get("responsabile"):
            self.add_error("responsabile", "Indica il responsabile: per questa NC la CAR si apre da sola.")
        return dati


class RapportoEsternoForm(forms.Form):
    ETICHETTA = "Rapporto"
    file = forms.FileField(label="Rapporto dell'ente (PDF)")

    def __init__(self, *args, self_lpt: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        if self_lpt:
            self.fields["file"].label = "Verbale (PDF)"

    def clean_file(self):
        caricato = self.cleaned_data["file"]
        try:
            validate_extension_and_mime(caricato, allowed_extensions={".pdf"}, allowed_mimes={"application/pdf"},
                                        max_bytes=DOCUMENT_MAX_BYTES, label=self.ETICHETTA, allow_empty=False)
        except UploadMimeValidationError as exc:
            raise forms.ValidationError(str(exc)) from exc
        return caricato


class DocumentoAuditForm(RapportoEsternoForm):
    ETICHETTA = "Documento"
    tipo = forms.ChoiceField(label="Tipo di documento", choices=AuditDocumento.TIPO_CHOICES,
                             widget=forms.Select(attrs={"style": "min-width:190px;width:auto"}))
    file = forms.FileField(label="File (PDF)", widget=forms.ClearableFileInput(attrs={"accept": ".pdf"}))


class CertificatoDocumentoForm(RapportoEsternoForm):
    ETICHETTA = "Certificato"
    file = forms.FileField(label="Certificato (PDF)")
