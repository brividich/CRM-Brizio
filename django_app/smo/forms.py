from __future__ import annotations

from django import forms

from .models import SchedaModifica as SMO, SmoImpostazioni

_TA = {"rows": 3}


class SmoForm(forms.ModelForm):
    class Meta:
        model = SMO
        fields = (
            "pn", "esponente", "denominazione", "op_titolo", "macchina", "origine", "priorita",
            "mod_attrezzatura", "mod_programma", "mod_ciclo", "attrezzatura", "utensili",
            "programma", "revisione_prima", "programma_origine", "ciclo_fasi",
            "motivazione", "descrizione", "metodo_controllo", "note", "esecutore", "scadenza",
            "cmm_programma", "cmm_quota",
        )
        widgets = {
            "motivazione": forms.Textarea(attrs={**_TA, "placeholder": "Perché serve la modifica (es. quota in deriva, NC, richiesta cliente)"}),
            "descrizione": forms.Textarea(attrs={**_TA, "placeholder": "Cosa cambiare, nel dettaglio"}),
            "metodo_controllo": forms.Textarea(attrs={**_TA, "placeholder": "Come si verifica che la modifica funziona (es. CMM sui primi 3 pezzi, quota X)"}),
            "note": forms.Textarea(attrs={"rows": 2}),
            "scadenza": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "cmm_programma": forms.HiddenInput(),
            "cmm_quota": forms.HiddenInput(),
        }
        labels = {
            "pn": "Articolo (P/N)", "esponente": "ESP", "op_titolo": "OP (se riguarda un ordine)",
            "attrezzatura": "Attrezzatura (AT) del P/N", "utensili": "Utensili / altro",
            "revisione_prima": "Revisione attuale", "esecutore": "Chi esegue",
            "scadenza": "Scadenza (vuota = proposta dalle Impostazioni)",
        }

    def __init__(self, *args, esecutori=None, **kwargs):
        super().__init__(*args, **kwargs)
        from attrezzature.models import Attrezzatura

        pn = (self.data.get("pn") if self.is_bound else None) or self.initial.get("pn") or self.instance.pn or ""
        qs = Attrezzatura.objects.filter(part_number__iexact=pn.strip()).order_by("codice") if pn else Attrezzatura.objects.none()
        if self.instance.attrezzatura_id:
            qs = qs | Attrezzatura.objects.filter(pk=self.instance.attrezzatura_id)
        self.fields["attrezzatura"].queryset = qs
        self.fields["attrezzatura"].empty_label = "—" if qs.exists() else "Nessuna attrezzatura registrata per questo P/N"
        self.fields["attrezzatura"].required = False
        ids = [u.pk for u in (esecutori or [])]
        if self.instance.esecutore_id:
            ids.append(self.instance.esecutore_id)
        from django.contrib.auth import get_user_model

        self.fields["esecutore"].queryset = get_user_model().objects.filter(pk__in=ids).order_by("last_name", "first_name")
        self.fields["esecutore"].label_from_instance = lambda u: (f"{u.last_name} {u.first_name}".strip().upper() or u.username)
        self.fields["esecutore"].empty_label = "Nessuno: la prende chi è libero"
        self.fields["esecutore"].required = False

    def clean_pn(self):
        from tasks.identity import normalize_part_number

        pn = normalize_part_number(self.cleaned_data.get("pn") or "")
        if not pn:
            raise forms.ValidationError("Indica il P/N.")
        return pn

    def clean(self):
        d = super().clean()
        if not (d.get("mod_attrezzatura") or d.get("mod_programma") or d.get("mod_ciclo")):
            raise forms.ValidationError("Scegli almeno una tipologia: attrezzatura/utensili, programma o ciclo.")
        if d.get("mod_programma") and not (d.get("programma") or "").strip():
            self.add_error("programma", "Modifica al programma: indica quale programma.")
        if d.get("origine") == SMO.Origine.NUOVO_PN and not (d.get("programma_origine") or "").strip():
            self.add_error("programma_origine", "Per un nuovo P/N indica il programma da cui si parte (MT CN 02 §6.1.5).")
        if d.get("mod_ciclo") and not (d.get("ciclo_fasi") or "").strip():
            self.add_error("ciclo_fasi", "Modifica al ciclo: indica le fasi.")
        if d.get("mod_attrezzatura") and not (d.get("attrezzatura") or (d.get("utensili") or "").strip()):
            self.add_error("utensili", "Indica l'attrezzatura o gli utensili da modificare.")
        return d


class ImpostazioniForm(forms.ModelForm):
    class Meta:
        model = SmoImpostazioni
        fields = ("giorni_scadenza", "giorni_scadenza_urgente", "esecutori", "verificatori", "avvisi_email")
        widgets = {"esecutori": forms.CheckboxSelectMultiple, "verificatori": forms.CheckboxSelectMultiple}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from django.contrib.auth import get_user_model

        qs = get_user_model().objects.filter(is_active=True).exclude(last_name="", first_name="").order_by("last_name", "first_name")
        for f in ("esecutori", "verificatori"):
            self.fields[f].queryset = qs
            self.fields[f].label_from_instance = lambda u: f"{u.last_name} {u.first_name}".strip().upper()
