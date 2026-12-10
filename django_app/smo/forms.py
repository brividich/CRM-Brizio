from __future__ import annotations

from django import forms

from .models import SchedaModifica as SMO, SmoImpostazioni

_TA = {"rows": 3}


def _cerca(campo: str, segnaposto: str) -> forms.TextInput:
    """Campo di testo con i suggerimenti mentre si scrive (smo/js/smo-suggerisci.js)."""
    return forms.TextInput(attrs={"data-smo-suggerisci": campo, "autocomplete": "off", "placeholder": segnaposto})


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
            "pn": _cerca("pn", "Scrivi per cercare nel catalogo P/N"),
            "op_titolo": _cerca("op", "OP del P/N"),
            "macchina": _cerca("macchina", "Macchina di lavoro"),
            "programma": _cerca("programma", "Programmi già usati per il P/N"),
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

        from . import programmi

        # «Altri programmi» (n.50): campi ripetuti fuori dal ModelForm, salvati da ``programmi.salva_altri``.
        self.altri = programmi.altri_da_post(self.data) if self.is_bound else []

        from .attrezzatura import per_pn

        pn = (self.data.get("pn") if self.is_bound else None) or self.initial.get("pn") or self.instance.pn or ""
        # P/N principale o aggiuntivo dell'attrezzatura; più quella già scelta.
        ids = list(per_pn(pn).values_list("pk", flat=True))
        if self.instance.attrezzatura_id:
            ids.append(self.instance.attrezzatura_id)
        if str(self.initial.get("attrezzatura") or "").isdigit():
            ids.append(int(self.initial["attrezzatura"]))
        qs = Attrezzatura.objects.filter(pk__in=ids).order_by("codice")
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
        from . import programmi

        for e in programmi.errori_altri(self.altri, mod_programma=bool(d.get("mod_programma")),
                                        primo=d.get("programma") or ""):
            self.add_error(None, e)
        if d.get("mod_ciclo") and not (d.get("ciclo_fasi") or "").strip():
            self.add_error("ciclo_fasi", "Modifica al ciclo: indica le fasi.")
        if d.get("mod_attrezzatura") and not (d.get("attrezzatura") or (d.get("utensili") or "").strip()):
            self.add_error("utensili", "Indica l'attrezzatura o gli utensili da modificare.")
        return d


class ImpostazioniForm(forms.ModelForm):
    RUOLI = ("ruoli_redattore", "ruoli_esecutore", "ruoli_verificatore")

    class Meta:
        model = SmoImpostazioni
        fields = ("giorni_scadenza", "giorni_scadenza_urgente", "ruoli_redattore", "ruoli_esecutore", "ruoli_verificatore",
                  "avvisi_email")
        widgets = {"ruoli_redattore": forms.CheckboxSelectMultiple, "ruoli_esecutore": forms.CheckboxSelectMultiple,
                   "ruoli_verificatore": forms.CheckboxSelectMultiple}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from anagrafica.models import RuoloOperativo
        from timbri.firme import utenti_del_ruolo

        qs = RuoloOperativo.objects.filter(is_active=True).order_by("sigla", "nome")
        persone = {r.pk: len(utenti_del_ruolo(r)) for r in qs}

        def etichetta(r):
            nome = f"{r.sigla} · {r.nome}" if r.sigla and r.sigla != r.nome else r.nome
            n = persone.get(r.pk, 0)
            return f"{nome} ({n} person{'a' if n == 1 else 'e'})"

        for f in self.RUOLI:
            self.fields[f].queryset = qs
            self.fields[f].label_from_instance = etichetta