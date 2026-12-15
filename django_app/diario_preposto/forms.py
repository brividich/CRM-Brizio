from datetime import timedelta

from django import forms
from django.utils import timezone

from .models import SegnalazionePreposto

# Margine per l'orologio del PC di chi compila: oltre, la data è nel futuro.
TOLLERANZA_DATA_FUTURA = timedelta(minutes=10)


class SegnalazioneForm(forms.ModelForm):
    MSG_CONFLITTO = (
        "Nel frattempo qualcun altro ha modificato questa segnalazione: le tue modifiche "
        "non sono state salvate. Riapri la segnalazione per vedere la versione attuale."
    )

    data_segnalazione = forms.DateTimeField(
        widget=forms.DateTimeInput(
            attrs={"type": "datetime-local", "class": "form-control"},
            format="%Y-%m-%dT%H:%M",
        ),
        input_formats=["%Y-%m-%dT%H:%M", "%d/%m/%Y %H:%M"],
        label="Data segnalazione",
    )
    # Versione letta all'apertura della modifica (updated_at): se al salvataggio
    # non coincide più, un altro utente ha salvato nel frattempo.
    versione = forms.CharField(required=False, widget=forms.HiddenInput)
    lavoratore = forms.TypedChoiceField(
        label="Lavoratore coinvolto", required=False, coerce=int, empty_value=None,
        help_text="Facoltativo: la segnalazione compare nella scheda della persona e può aprire una richiesta "
                  "di formazione.",
        widget=forms.Select(attrs={"class": "form-control"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from core import naming
        from core.legacy_anagrafica import fetch_anagrafica_rows

        try:
            righe = [r for r in fetch_anagrafica_rows(deduplicate=True) if r.get("attivo", True)]
        except Exception:
            righe = []
        scelte = sorted(((int(r["id"]), naming.nome_completo(r.get("nome"), r.get("cognome"))) for r in righe
                         if r.get("id")), key=lambda x: x[1].casefold())
        attuale = getattr(self.instance, "lavoratore_legacy_id", None)
        if attuale and attuale not in {i for i, _ in scelte}:  # ex dipendente già scelto: resta selezionabile
            scelte.append((attuale, self.instance.lavoratore_nome or f"#{attuale}"))
        self.fields["lavoratore"].choices = [("", "— Nessuno —"), *scelte]
        self._nomi_lavoratori = dict(scelte)
        if attuale and not self.is_bound:
            self.initial["lavoratore"] = attuale

    def save(self, commit=True):
        obj = super().save(commit=False)
        lid = self.cleaned_data.get("lavoratore")
        obj.lavoratore_legacy_id = lid
        obj.lavoratore_nome = (self._nomi_lavoratori.get(lid, "") if lid else "")[:200]
        if commit:
            obj.save()
        return obj

    class Meta:
        model = SegnalazionePreposto
        fields = ["data_segnalazione", "titolo", "descrizione"]
        labels = {
            "titolo": "Titolo",
            "descrizione": "Descrizione della segnalazione",
        }
        widgets = {
            "titolo": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Titolo segnalazione"}
            ),
            "descrizione": forms.Textarea(
                attrs={"class": "form-control", "rows": 7, "placeholder": "Descrizione..."}
            ),
        }

    def clean_data_segnalazione(self):
        value = self.cleaned_data["data_segnalazione"]
        if value and value > timezone.now() + TOLLERANZA_DATA_FUTURA:
            raise forms.ValidationError("La data della segnalazione non può essere nel futuro.")
        return value

    def clean_titolo(self):
        value = (self.cleaned_data.get("titolo") or "").strip()
        if not value:
            raise forms.ValidationError("Il titolo è obbligatorio.")
        return value

    def clean_descrizione(self):
        value = (self.cleaned_data.get("descrizione") or "").strip()
        if not value:
            raise forms.ValidationError("La descrizione è obbligatoria.")
        return value


class EliminaSegnalazioneForm(forms.Form):
    motivo = forms.CharField(min_length=5, max_length=500, strip=True)
