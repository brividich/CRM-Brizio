"""Impostazioni degli audit in quattro schede: generali, CAR (termini e incarichi), Self Audit LPT, deleghe."""
from __future__ import annotations

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.audit import log_action
from core.persone_tendine import etichetta_utente, imposta_tendina_persone, utenti_in_forza

from .acl_bootstrap import PERM_AUDIT_APPROVA
from .models import AuditEsterno, Certificazione, DelegaIncarico, IncaricoAudit, RegolaCAR
from .services import incarichi
from .services import programma as programma_service
from .services import regole_car
from .views import MODULE, _has_perm, _nega

SCHEDE = [("generali", "Generali"), ("car", "CAR"), ("self", "Self Audit LPT"), ("deleghe", "Deleghe")]
_PAGINA = "sistema_gestione/pages/audit_impostazioni.html"


class ImpostazioniForm(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for chiave, (label, _default, tipo) in programma_service.IMPOSTAZIONI.items():
            nome = chiave.replace(".", "__")
            valore = programma_service.impostazione(chiave)
            if tipo == "bool":
                self.fields[nome] = forms.BooleanField(label=label, required=False, initial=programma_service.impostazione_attiva(chiave))
            elif tipo == "int":
                self.fields[nome] = forms.IntegerField(label=label, min_value=1, max_value=365, initial=int(valore or 0) or None)
            elif tipo == "qualifica":
                from anagrafica.models import TipoQualifica

                scelte = [("", "— Nessun collegamento —")]
                scelte += [(str(pk), n) for pk, n in TipoQualifica.objects.filter(is_active=True)
                           .order_by("nome").values_list("pk", "nome")]
                self.fields[nome] = forms.ChoiceField(label=label, required=False, choices=scelte, initial=valore)
            else:
                self.fields[nome] = forms.CharField(label=label, required=False, max_length=500, initial=valore)

    def valori(self) -> dict[str, str]:
        out = {}
        for chiave, (_label, _default, tipo) in programma_service.IMPOSTAZIONI.items():
            valore = self.cleaned_data[chiave.replace(".", "__")]
            out[chiave] = ("1" if valore else "0") if tipo == "bool" else str(valore if valore is not None else "")
        return out


class RegolaCarForm(forms.ModelForm):
    """La regola generale (senza cliente, con tutti i valori) o l'eccezione di un cliente o ente (vuoto = generale)."""

    class Meta:
        model = RegolaCAR
        fields = ["ente", "contenimento_valore", "contenimento_unita", "analisi_valore", "analisi_unita",
                  "chiusura_valore", "chiusura_unita", "decorrenza", "apertura"]

    def __init__(self, *args, generale: bool, **kwargs):
        super().__init__(*args, **kwargs)
        self.generale = generale
        base = regole_car.risolvi(None)
        for t in RegolaCAR.TERMINI:
            campo = self.fields[f"{t}_valore"]
            campo.min_value = 1
            campo.widget.attrs.update({"min": 1, "max": 365, "inputmode": "numeric"})
            campo.required = generale and t != "contenimento"
            if not generale:
                campo.help_text = f"Vuoto = {regole_car.durata_testo(base.termini[t])}."
        if generale:
            del self.fields["ente"]
            for nome in ("decorrenza", "apertura"):
                self.fields[nome].required = True
                self.fields[nome].choices = self.fields[nome].choices[1:] if not self.fields[nome].choices[0][0] else self.fields[nome].choices
        else:
            self.fields["ente"].required = True
            self.fields["ente"].widget.attrs.update({"list": "enti-noti", "autocomplete": "off"})
            for nome, valore in (("decorrenza", base.decorrenza), ("apertura", base.apertura)):
                scelte = [c for c in self.fields[nome].choices if c[0]]
                self.fields[nome].choices = [("", f"Come la regola generale: {dict(scelte)[valore]}"), *scelte]

    def clean_ente(self):
        ente = " ".join((self.cleaned_data.get("ente") or "").split())
        if not regole_car._parole(ente).strip():
            raise forms.ValidationError("Scrivi il nome del cliente o dell'ente.")
        if RegolaCAR.objects.filter(ente__iexact=ente).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Per questo cliente o ente c'è già una regola: modificala dall'elenco.")
        return ente

    def clean(self):
        dati = super().clean()
        for t in RegolaCAR.TERMINI:
            valore = dati.get(f"{t}_valore")
            if valore is not None and not 1 <= valore <= 365:
                self.add_error(f"{t}_valore", "Indica un numero da 1 a 365.")
        if not self.errors and not self.generale and not any(
                dati.get(c) for c in ("contenimento_valore", "analisi_valore", "chiusura_valore", "decorrenza", "apertura")):
            raise forms.ValidationError("Indica almeno un valore diverso dalla regola generale.")
        return dati

    @property
    def termini(self):
        return [(self[f"{t}_valore"], self[f"{t}_unita"]) for t in RegolaCAR.TERMINI]


class IncarichiForm(forms.Form):
    """Una tendina per funzione: gruppi, ruoli dell'organigramma, ruoli del portale e persone insieme."""

    def __init__(self, *args, codici, **kwargs):
        super().__init__(*args, **kwargs)
        from core.models import AccessGroup
        from core.operational_roles import get_active_roles

        self.codici = codici
        self.incarichi = {i.funzione: i for i in IncaricoAudit.objects.filter(funzione__in=codici)
                          .prefetch_related("ruoli_organigramma", "ruoli_portale", "persone")}
        ruoli = [(f"r:{r.pk}", r.etichetta) for r in get_active_roles()]
        portale = [(f"p:{g.pk}", g.label) for g in AccessGroup.objects.filter(is_active=True, amministratore=False).order_by("label")]
        utenti = [(f"u:{u.pk}", etichetta_utente(u)) for u in utenti_in_forza()]
        noti = {v for v, _e in ruoli + portale + utenti}
        for codice in codici:
            funzione = incarichi.FUNZIONI[codice]
            incarico = self.incarichi.get(codice)
            if incarico is None:
                scelti = [f"g:{g}" for g in funzione.proposti]
                altri = []
            else:
                scelti = [f"g:{g}" for g in incarico.include]
                scelti += [f"r:{r.pk}" for r in incarico.ruoli_organigramma.all()]
                scelti += [f"p:{g.pk}" for g in incarico.ruoli_portale.all()]
                scelti += [f"u:{u.pk}" for u in incarico.persone.all()]
                # Una scelta salvata resta visibile (e si può togliere) anche se il ruolo o la persona non è più attiva.
                altri = [(f"r:{r.pk}", f"{r.etichetta} (non attivo)") for r in incarico.ruoli_organigramma.all()]
                altri += [(f"p:{g.pk}", f"{g.label} (non attivo)") for g in incarico.ruoli_portale.all()]
                altri += [(f"u:{u.pk}", f"{etichetta_utente(u)} (non in forza)") for u in incarico.persone.all()]
                altri = [a for a in altri if a[0] not in noti]
            scelte = []
            if funzione.include:
                scelte.append(("Già definiti", [(f"g:{g}", incarichi.GRUPPI[g]) for g in funzione.include]))
            scelte += [("Ruoli dell'organigramma", ruoli), ("Ruoli del portale", portale), ("Persone", utenti)]
            if altri:
                scelte.append(("Non più attivi", altri))
            self.fields[codice] = forms.MultipleChoiceField(
                label=funzione.etichetta, required=False, initial=scelti, choices=[(n, v) for n, v in scelte if v],
                widget=forms.SelectMultiple(attrs={"class": "js-searchable", "data-placeholder": "Cerca ruolo o persona…"}))

    @property
    def righe(self):
        """Campo, chi è incaricato oggi e l'avviso quando la funzione resterebbe scoperta."""
        out = []
        for codice in self.codici:
            funzione = incarichi.FUNZIONI[codice]
            configurato = incarichi.configurato(self.incarichi.get(codice))
            nomi = [etichetta_utente(u) for u in incarichi.persone(codice)]
            out.append({
                "campo": self[codice], "nomi": nomi, "configurato": configurato,
                "da_salvare": bool(funzione.proposti and codice not in self.incarichi),
                "permesso": incarichi.PERMESSI.get(funzione.permesso, ""), "scoperto": configurato and not nomi,
            })
        return out

    @transaction.atomic
    def salva(self) -> dict:
        cambiati = {}
        for codice in self.codici:
            valori = self.cleaned_data[codice]
            per_tipo = {t: [v[2:] for v in valori if v.startswith(f"{t}:")] for t in "grpu"}
            incarico, nuovo = IncaricoAudit.objects.get_or_create(funzione=codice)
            prima = [] if nuovo else sorted(self.fields[codice].initial)
            incarico.include = per_tipo["g"]
            incarico.save()
            incarico.ruoli_organigramma.set(int(v) for v in per_tipo["r"])
            incarico.ruoli_portale.set(int(v) for v in per_tipo["p"])
            incarico.persone.set(int(v) for v in per_tipo["u"])
            if prima != sorted(valori):
                cambiati[codice] = {"da": prima, "a": sorted(valori)}
        return cambiati


class DelegaForm(forms.ModelForm):
    funzione = forms.ChoiceField(label="Funzione")

    class Meta:
        model = DelegaIncarico
        fields = ["funzione", "delegato", "dal", "al", "motivo"]
        widgets = {c: forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d") for c in ("dal", "al")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        gruppi = {"car": "CAR e rilievi", "self": "Self Audit LPT"}
        self.fields["funzione"].choices = [("", "Scegli…")] + [
            (nome, [(c, f.etichetta) for c, f in incarichi.FUNZIONI.items() if f.gruppo == g]) for g, nome in gruppi.items()]
        imposta_tendina_persone(self.fields["delegato"], utenti_in_forza())
        self.fields["delegato"].widget.attrs["class"] = "js-searchable"

    def clean(self):
        dati = super().clean()
        dal, al = dati.get("dal"), dati.get("al")
        if al and al < timezone.localdate():
            self.add_error("al", "La delega sarebbe già finita.")
        elif dal and al and al < dal:
            self.add_error("al", "La fine non può precedere l'inizio.")
        return dati


def _consentito(request) -> bool:
    from core.permessi.impostazioni import impostazioni_o

    return impostazioni_o(request, "sistema_gestione", lambda r: _has_perm(r, PERM_AUDIT_APPROVA))


def _rifiuta(request):
    return _nega(request, "Le impostazioni degli audit sono riservate a RSGI/Direzione.")


def _url(scheda: str, ancora: str = "") -> str:
    return f"{reverse('sistema_gestione:audit_impostazioni')}?scheda={scheda}" + (f"#{ancora}" if ancora else "")


def _pagina(request, scheda: str, **extra):
    return render(request, _PAGINA, {"page_title": "Impostazioni degli audit", "scheda": scheda, "schede": SCHEDE, **extra})


def _riga_regola(regola: RegolaCAR, base: RegolaCAR) -> dict:
    risolta = regole_car.risolvi(regola, base)
    return {
        "regola": regola,
        "termini": [{"testo": regole_car.durata_testo(risolta.termini[t]),
                     "ereditato": not getattr(regola, f"{t}_valore")} for t in RegolaCAR.TERMINI],
        "decorrenza": {"testo": dict(RegolaCAR.DECORRENZA_CHOICES)[risolta.decorrenza], "ereditato": not regola.decorrenza},
        "apertura": {"testo": dict(RegolaCAR.APERTURA_CHOICES)[risolta.apertura], "ereditato": not regola.apertura},
    }


@login_required
def impostazioni(request):
    if not _consentito(request):
        return _rifiuta(request)
    scheda = request.GET.get("scheda", "generali")
    if scheda not in dict(SCHEDE):
        scheda = "generali"
    return {"generali": _generali, "car": _car, "self": _self, "deleghe": _deleghe}[scheda](request)


def _generali(request):
    form = ImpostazioniForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        from core.models import SiteConfig

        prima = {k: programma_service.impostazione(k) for k in programma_service.IMPOSTAZIONI}
        dopo = form.valori()
        for chiave, valore in dopo.items():
            SiteConfig.set(chiave, valore, programma_service.IMPOSTAZIONI[chiave][0][:300])
        cambiate = {k: {"da": prima[k], "a": v} for k, v in dopo.items() if prima[k] != v}
        log_action(request, "audit_impostazioni", MODULE, {"cambiate": cambiate})
        messages.success(request, "Impostazioni degli audit salvate.")
        return redirect("sistema_gestione:audit_impostazioni")
    return _pagina(request, "generali", form=form)


def _salva_incarichi(request, form, scheda: str):
    cambiati = form.salva()
    log_action(request, "audit_incarichi", MODULE, {"cambiati": cambiati})
    messages.success(request, "Incarichi salvati.")
    return redirect(_url(scheda, "incarichi"))


def _car(request):
    codici = [c for c, f in incarichi.FUNZIONI.items() if f.gruppo == "car"]
    azione = request.POST.get("azione", "") if request.method == "POST" else ""
    base = regole_car.generale()
    form = RegolaCarForm(request.POST if azione == "regola" else None, instance=base, generale=True)
    form_incarichi = IncarichiForm(request.POST if azione == "incarichi" else None, codici=codici)
    if azione == "regola" and form.is_valid():
        _salva_regola(request, form)
        return redirect(_url("car"))
    if azione == "incarichi" and form_incarichi.is_valid():
        return _salva_incarichi(request, form_incarichi, "car")
    base = regole_car.generale()  # il form non valido ha già toccato l'istanza
    return _pagina(request, "car", form_regola=form, form_incarichi=form_incarichi,
                   eccezioni=[_riga_regola(r, base) for r in RegolaCAR.objects.exclude(ente="")])


def _self(request):
    form = IncarichiForm(request.POST or None, codici=incarichi.SELF)
    if request.method == "POST" and form.is_valid():
        return _salva_incarichi(request, form, "self")
    return _pagina(request, "self", form_incarichi=form)


def _deleghe(request):
    form = DelegaForm(request.POST or None, initial={"dal": timezone.localdate()})
    if request.method == "POST" and form.is_valid():
        delega = form.save(commit=False)
        delega.creata_da = request.user
        delega.save()
        log_action(request, "audit_delega_creata", MODULE, {
            "funzione": delega.funzione, "delegato": delega.delegato_id, "dal": delega.dal.isoformat(),
            "al": delega.al.isoformat() if delega.al else ""}, oggetto=delega)
        messages.success(request, "Delega registrata.")
        return redirect(_url("deleghe"))
    oggi = timezone.localdate()
    righe = []
    for d in DelegaIncarico.objects.select_related("delegato", "creata_da", "revocata_da")[:200]:
        funzione = incarichi.FUNZIONI.get(d.funzione)
        stato = ("Revocata" if d.revocata_il else "Finita" if d.al and d.al < oggi
                 else "Non ancora iniziata" if d.dal > oggi else "In corso")
        righe.append({"delega": d, "funzione": funzione.etichetta if funzione else d.funzione, "stato": stato,
                      "revocabile": stato in ("In corso", "Non ancora iniziata")})
    return _pagina(request, "deleghe", form=form, deleghe=righe)


def _salva_regola(request, form) -> RegolaCAR:
    regola = form.save(commit=False)
    regola.aggiornata_da = request.user
    regola.save()
    log_action(request, "audit_regola_car", MODULE, {
        "ente": regola.ente or "generale", "campi": {c: str(form.cleaned_data[c] or "") for c in form.changed_data}},
        oggetto=regola)
    messages.success(request, f"{'Regola di ' + regola.ente if regola.ente else 'Regola generale'} salvata. "
                              "Vale per le CAR che si aprono da ora.")
    return regola


@login_required
def regola_modifica(request, pk: int | None = None):
    if not _consentito(request):
        return _rifiuta(request)
    regola = get_object_or_404(RegolaCAR.objects.exclude(ente=""), pk=pk) if pk else None
    form = RegolaCarForm(request.POST or None, instance=regola, generale=False)
    if request.method == "POST" and form.is_valid():
        _salva_regola(request, form)
        return redirect(_url("car", "eccezioni"))
    enti = {" ".join(e.split()) for e in [
        *AuditEsterno.objects.exclude(tipo=AuditEsterno.TIPO_SELF).values_list("ente", flat=True).distinct(),
        *Certificazione.objects.values_list("ente", flat=True).distinct()] if e.strip()}
    return _pagina(request, "car", form_eccezione=form, oggetto=regola, enti_noti=sorted(enti, key=str.casefold))


@login_required
@require_POST
def regola_elimina(request, pk: int):
    if not _consentito(request):
        return _rifiuta(request)
    regola = get_object_or_404(RegolaCAR.objects.exclude(ente=""), pk=pk)
    log_action(request, "audit_regola_car_tolta", MODULE, {"ente": regola.ente}, oggetto=regola)
    regola.delete()
    messages.success(request, f"Regola di {regola.ente} tolta: vale la regola generale. Le CAR già aperte non cambiano.")
    return redirect(_url("car", "eccezioni"))


@login_required
@require_POST
@transaction.atomic
def delega_revoca(request, pk: int):
    if not _consentito(request):
        return _rifiuta(request)
    delega = get_object_or_404(DelegaIncarico.objects.select_for_update(), pk=pk)
    if delega.revocata_il is None:
        delega.revocata_il = timezone.now()
        delega.revocata_da = request.user
        delega.save(update_fields=["revocata_il", "revocata_da"])
        log_action(request, "audit_delega_revocata", MODULE, {"funzione": delega.funzione,
                                                              "delegato": delega.delegato_id}, oggetto=delega)
        messages.success(request, "Delega revocata.")
    return redirect(_url("deleghe"))
