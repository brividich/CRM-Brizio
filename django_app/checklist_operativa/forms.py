from __future__ import annotations

from django import forms
from django.db.models import Q

from anagrafica.models import Reparto
from core.legacy_models import AnagraficaDipendente

from .models import ChecklistImpostazioni, ChecklistTaskTemplate, ChiusuraEvento, ChiusuraProposta, ChiusuraVoce


def _responsabili_queryset():
    # Solo dipendenti collegati a un account utente: sono gli unici che possono
    # accedere alla pagina "Gestione" e confermare i propri task. E solo chi è
    # ancora in forza (regola unica delle tendine persone).
    from core.persone_tendine import anagrafica_in_forza

    return anagrafica_in_forza(AnagraficaDipendente.objects.filter(utente_id__isnull=False))


def _prepara_vice(form) -> None:
    """Configura il campo ``vice_responsabili``, uguale su template e voce."""
    campo = form.fields["vice_responsabili"]
    campo.queryset = _responsabili_queryset()
    campo.required = False
    campo.widget.attrs.update({"class": "hub-select co-multi", "size": "6"})
    campo.help_text = (
        "Chi può confermare al posto del responsabile se è assente. "
        "Tieni premuto CTRL per sceglierne più di uno."
    )


def _valida_vice(form):
    """Il responsabile non è vice di se stesso: sarebbe una delega che non delega."""
    responsabile = form.cleaned_data.get("responsabile")
    vice = form.cleaned_data.get("vice_responsabili")
    if responsabile and vice and responsabile in vice:
        form.add_error(
            "vice_responsabili",
            "Il responsabile non può essere anche vice di se stesso: "
            "scegli un collega diverso.",
        )


class ChecklistTaskTemplateForm(forms.ModelForm):
    class Meta:
        model = ChecklistTaskTemplate
        fields = [
            "descrizione", "responsabile", "vice_responsabili",
            "reparto", "ordine", "attivo",
            "da_riaccendere", "riaccensione_testo", "riaccensione_anticipo_min", "note",
        ]
        widgets = {
            "descrizione": forms.Textarea(attrs={"rows": 2, "class": "hub-input"}),
            "ordine": forms.NumberInput(attrs={"class": "hub-input"}),
            "riaccensione_testo": forms.TextInput(attrs={"class": "hub-input", "placeholder": "Es. Riaccendere la caldaia della mensa"}),
            "riaccensione_anticipo_min": forms.NumberInput(attrs={"class": "hub-input", "min": 0, "max": 2880, "step": 15}),
            "note": forms.Textarea(attrs={"rows": 2, "class": "hub-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["responsabile"].queryset = _responsabili_queryset()
        self.fields["responsabile"].required = False
        self.fields["responsabile"].widget.attrs["class"] = "hub-select"
        self.fields["attivo"].widget.attrs["class"] = "hub-checkbox"
        self.fields["da_riaccendere"].widget.attrs["class"] = "hub-checkbox"
        self.fields["riaccensione_anticipo_min"].required = False
        _prepara_vice(self)
        # Reparti dal catalogo di anagrafica: i disattivati restano fuori, ma se
        # una mansione ne ha già uno disattivato lo si continua a vedere invece
        # di azzerarlo alla prima modifica.
        reparti = Reparto.objects.filter(is_active=True)
        corrente = getattr(self.instance, "reparto_id", None)
        if corrente:
            reparti = Reparto.objects.filter(Q(is_active=True) | Q(pk=corrente))
        self.fields["reparto"].queryset = reparti.order_by("nome")
        self.fields["reparto"].required = False
        self.fields["reparto"].empty_label = "— nessun reparto —"
        self.fields["reparto"].widget.attrs["class"] = "hub-select"

    def clean_riaccensione_anticipo_min(self):
        minuti = self.cleaned_data.get("riaccensione_anticipo_min") or 0
        if minuti > 2880:
            raise forms.ValidationError("Al massimo 2880 minuti (2 giorni).")
        return minuti

    def clean(self):
        cd = super().clean()
        _valida_vice(self)
        return cd


def _valida_riapertura(form, data_inizio, data_fine) -> None:
    giorno = form.cleaned_data.get("riapertura_il")
    ultimo = data_fine or data_inizio
    if giorno and ultimo and giorno <= ultimo:
        form.add_error("riapertura_il", "La riapertura deve venire dopo la fine della chiusura.")


class ChiusuraEventoForm(forms.ModelForm):
    invia_invito = forms.BooleanField(
        required=False, initial=True,
        label="Manda subito a responsabili e vice la mail con il link alla loro checklist",
    )

    class Meta:
        model = ChiusuraEvento
        fields = ["nome", "data_inizio", "data_fine", "riapertura_il", "riapertura_ora", "note", "avvisa_creatore", "avvisa_coinvolti"]
        widgets = {
            "nome": forms.TextInput(attrs={"class": "hub-input", "placeholder": "Es. Ferie estive 2026"}),
            "data_inizio": forms.DateInput(attrs={"class": "hub-input", "type": "date"}, format="%Y-%m-%d"),
            "data_fine": forms.DateInput(attrs={"class": "hub-input", "type": "date"}, format="%Y-%m-%d"),
            "riapertura_il": forms.DateInput(attrs={"class": "hub-input", "type": "date"}, format="%Y-%m-%d"),
            "riapertura_ora": forms.TimeInput(attrs={"class": "hub-input", "type": "time"}, format="%H:%M"),
            "note": forms.Textarea(attrs={"rows": 2, "class": "hub-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["riapertura_ora"].required = False

    def clean_riapertura_ora(self):
        return self.cleaned_data.get("riapertura_ora") or ChiusuraEvento._meta.get_field("riapertura_ora").default

    def clean(self):
        cd = super().clean()
        data_inizio, data_fine = cd.get("data_inizio"), cd.get("data_fine")
        if data_inizio and data_fine and data_fine < data_inizio:
            self.add_error("data_fine", "La data di fine non può precedere la data di inizio.")
        _valida_riapertura(self, data_inizio, data_fine)
        return cd


class RiaperturaForm(forms.ModelForm):
    """Giorno e ora del rientro, cambiati dalla pagina Riapertura."""

    class Meta:
        model = ChiusuraEvento
        fields = ["riapertura_il", "riapertura_ora"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["riapertura_il"].required = True

    def clean(self):
        cd = super().clean()
        _valida_riapertura(self, self.instance.data_inizio, self.instance.data_fine)
        return cd


class SceltaRiaccensioneForm(forms.Form):
    """Chi riaccende al rientro: alla conferma dello spegnimento e per una delega successiva."""

    riaccende = forms.ChoiceField(choices=[("io", "Me ne occupo io"), ("delega", "Delego un collega")], required=False)
    delegato = forms.ModelChoiceField(queryset=AnagraficaDipendente.objects.none(), required=False)
    nota_riaccensione = forms.CharField(required=False, max_length=500)
    entro = forms.DateTimeField(required=False, input_formats=["%Y-%m-%dT%H:%M"])

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        campo = self.fields["delegato"]
        campo.queryset = _responsabili_queryset()
        campo.empty_label = "Scegli il collega…"


class ChiusuraMailForm(forms.ModelForm):
    """Mail e avvisi di una chiusura (popup «Mail e avvisi» della scheda evento)."""

    class Meta:
        model = ChiusuraEvento
        fields = [
            "promemoria_attivi", "promemoria_giorni", "promemoria_ai_vice", "solleciti_dopo_inizio",
            "avvisa_creatore", "avvisa_coinvolti", "avvisa_altri", "avvisa_indirizzi",
        ]
        widgets = {
            "promemoria_giorni": forms.TextInput(attrs={"class": "hub-input", "placeholder": "7,3,1,0"}),
            "avvisa_indirizzi": forms.Textarea(attrs={
                "rows": 2, "class": "hub-input", "placeholder": "es. ufficio.tecnico@esempio.it",
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        campo = self.fields["avvisa_altri"]
        campo.queryset = _responsabili_queryset()
        campo.required = False
        campo.widget.attrs.update({"class": "hub-select co-multi", "size": "5"})
        campo.help_text = "Es. direzione o HSE. Tieni premuto CTRL per sceglierne più di uno."

    def clean_promemoria_giorni(self):
        testo = (self.cleaned_data.get("promemoria_giorni") or "").replace(";", ",")
        pezzi = [p.strip() for p in testo.split(",") if p.strip()]
        if any(not p.isdigit() or int(p) > 60 for p in pezzi):
            raise forms.ValidationError("Scrivi solo numeri di giorni fra 0 e 60, separati da virgola (es. 7,3,1,0).")
        if self.cleaned_data.get("promemoria_attivi") is not False and not pezzi:
            raise forms.ValidationError("Indica almeno un giorno, oppure spegni i promemoria automatici.")
        return ",".join(str(g) for g in sorted({int(p) for p in pezzi}, reverse=True))

    def clean_avvisa_indirizzi(self):
        import re

        from django.core.validators import validate_email

        pezzi = [p for p in re.split(r"[\s,;]+", self.cleaned_data.get("avvisa_indirizzi") or "") if p]
        sbagliati = []
        for p in pezzi:
            try:
                validate_email(p)
            except forms.ValidationError:
                sbagliati.append(p)
        if sbagliati:
            raise forms.ValidationError("Indirizzi non validi: " + ", ".join(sbagliati))
        return "\n".join(dict.fromkeys(pezzi))


class ChiusuraVoceForm(forms.ModelForm):
    da_riaccendere = forms.BooleanField(
        required=False, label="Da riaccendere al rientro (compare nella checklist di riapertura)",
    )

    class Meta:
        model = ChiusuraVoce
        fields = ["descrizione", "responsabile", "vice_responsabili", "ordine", "note"]
        widgets = {
            "descrizione": forms.Textarea(attrs={"rows": 2, "class": "hub-input"}),
            "ordine": forms.NumberInput(attrs={"class": "hub-input"}),
            "note": forms.Textarea(attrs={"rows": 2, "class": "hub-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["responsabile"].queryset = _responsabili_queryset()
        self.fields["responsabile"].required = False
        self.fields["responsabile"].widget.attrs["class"] = "hub-select"
        _prepara_vice(self)
        if self.instance.pk:
            self.fields["da_riaccendere"].initial = hasattr(self.instance, "riaccensione")

    def clean(self):
        cd = super().clean()
        _valida_vice(self)
        return cd


class VoceDaFareForm(forms.ModelForm):
    """«Da fare il:» di una voce: giorno obbligatorio, ora facoltativa (vuota = ora delle impostazioni)."""

    class Meta:
        model = ChiusuraVoce
        fields = ["da_fare_il", "entro_le"]
        widgets = {
            "da_fare_il": forms.DateInput(attrs={"type": "date", "class": "hub-input"}, format="%Y-%m-%d"),
            "entro_le": forms.TimeInput(attrs={"type": "time", "class": "hub-input"}, format="%H:%M"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["da_fare_il"].required = True


class ChecklistImpostazioniForm(forms.ModelForm):
    """Soglie di promemoria, sollecito e ALLARME delle voci con «Da fare il» (valgono per tutte le chiusure)."""

    class Meta:
        model = ChecklistImpostazioni
        fields = [
            "scadenze_attive", "ora_promemoria", "ora_se_manca", "sollecito_dopo_min", "allarme_dopo_min",
            "allarme_ripeti_min", "allarme_max", "riapertura_sollecito_min", "riapertura_allarme_min", "allarme_al_creatore", "allarme_altri", "allarme_indirizzi",
            "teams_endpoint", "telegram_attivo",
        ]
        widgets = {
            "ora_promemoria": forms.TimeInput(attrs={"type": "time", "class": "hub-input"}, format="%H:%M"),
            "ora_se_manca": forms.TimeInput(attrs={"type": "time", "class": "hub-input"}, format="%H:%M"),
            "sollecito_dopo_min": forms.NumberInput(attrs={"class": "hub-input", "min": 5, "max": 1440}),
            "allarme_dopo_min": forms.NumberInput(attrs={"class": "hub-input", "min": 5, "max": 2880}),
            "allarme_ripeti_min": forms.NumberInput(attrs={"class": "hub-input", "min": 0, "max": 1440}),
            "riapertura_sollecito_min": forms.NumberInput(attrs={"class": "hub-input", "min": 5, "max": 1440}),
            "riapertura_allarme_min": forms.NumberInput(attrs={"class": "hub-input", "min": 5, "max": 1440}),
            "allarme_max": forms.NumberInput(attrs={"class": "hub-input", "min": 1, "max": 50}),
            "allarme_indirizzi": forms.Textarea(attrs={"rows": 2, "class": "hub-input", "placeholder": "es. portineria@esempio.it"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        campo = self.fields["allarme_altri"]
        campo.queryset = _responsabili_queryset()
        campo.required = False
        campo.widget.attrs.update({"class": "hub-select co-multi", "size": "5"})
        campo.help_text = "Es. direzione, portineria, HSE. Tieni premuto CTRL per sceglierne più di uno."
        from automazioni.models import AutomationDeliveryEndpoint

        for nome in ("riapertura_sollecito_min", "riapertura_allarme_min"):
            self.fields[nome].required = False  # vuoto = resta il valore di prima
        ep = self.fields["teams_endpoint"]
        ep.queryset = AutomationDeliveryEndpoint.objects.filter(is_active=True).order_by("name")
        ep.required = False
        ep.widget.attrs["class"] = "hub-select"
        ep.empty_label = "Nessuno: solo mail e notifica nel portale"

    def clean(self):
        cd = super().clean()
        for nome in ("riapertura_sollecito_min", "riapertura_allarme_min"):
            if cd.get(nome) is None and nome not in self.errors:
                cd[nome] = self.initial.get(nome)
        soll, allarme = cd.get("sollecito_dopo_min"), cd.get("allarme_dopo_min")
        if soll is not None and soll < 5:
            self.add_error("sollecito_dopo_min", "Almeno 5 minuti: i controlli girano ogni 10 minuti.")
        if soll is not None and allarme is not None and allarme <= soll:
            self.add_error("allarme_dopo_min", "L'allarme deve partire dopo il sollecito.")
        r_soll, r_allarme = cd.get("riapertura_sollecito_min"), cd.get("riapertura_allarme_min")
        if r_soll is not None and r_allarme is not None and r_allarme <= r_soll:
            self.add_error("riapertura_allarme_min", "L'allarme deve partire dopo il sollecito.")
        if cd.get("allarme_max") is not None and cd["allarme_max"] < 1:
            self.add_error("allarme_max", "Almeno 1 allarme.")
        return cd

    def clean_allarme_indirizzi(self):
        import re

        from django.core.validators import validate_email

        pezzi = [p for p in re.split(r"[\s,;]+", self.cleaned_data.get("allarme_indirizzi") or "") if p]
        sbagliati = []
        for p in pezzi:
            try:
                validate_email(p)
            except forms.ValidationError:
                sbagliati.append(p)
        if sbagliati:
            raise forms.ValidationError("Indirizzi non validi: " + ", ".join(sbagliati))
        return "\n".join(dict.fromkeys(pezzi))


class ChiusuraPropostaForm(forms.ModelForm):
    class Meta:
        model = ChiusuraProposta
        fields = ["descrizione", "responsabile_suggerito"]
        widgets = {
            "descrizione": forms.Textarea(attrs={
                "rows": 2, "class": "hub-input",
                "placeholder": "Cosa proponi di aggiungere alla checklist?",
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["responsabile_suggerito"].queryset = _responsabili_queryset()
        self.fields["responsabile_suggerito"].required = False
        self.fields["responsabile_suggerito"].widget.attrs["class"] = "hub-select"
        self.fields["responsabile_suggerito"].label = "Responsabile suggerito (opzionale)"


class ChiusuraPropostaDecisioneForm(forms.Form):
    DECISIONE_CHOICES = [("approva", "Approva"), ("rifiuta", "Rifiuta")]

    decisione = forms.ChoiceField(choices=DECISIONE_CHOICES, widget=forms.RadioSelect)
    aggiungi_al_template = forms.BooleanField(
        required=False, label="Aggiungi anche come mansione permanente in configurazione",
    )
    note_admin = forms.CharField(
        required=False, widget=forms.Textarea(attrs={"rows": 2, "class": "hub-input"}),
    )
