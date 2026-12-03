"""«Trascrivi»: da una SMO cartacea scansionata a una SMO del portale, confermata da una persona.

Il modulo parte dai dati certi (P/N dalla cartella, programma dal nome del file) e dalla proposta dell'AI
(``smo/lettura_ai.py``) per il resto; chi trascrive confronta ogni campo con il PDF e salva. La SMO nasce con
il numero ``SMO-C-<n>`` (fuori dalla numerazione delle SMO del portale), con date e nomi come scritti sul
modulo, senza avvisi né passaggi sull'attrezzatura: è la registrazione di una scheda già esistente sulla carta.
"""
from __future__ import annotations

import re
from datetime import datetime, time

from django import forms
from django.db import transaction
from django.utils import timezone

from .models import SchedaModifica as SMO, SmoCartacea, SmoEvento, nome_utente

S = SMO.Stato
PROGRESSIVO_BASE = 900000      # (anno, progressivo) unico: le trascritte stanno sopra, le digitali le ignorano

STATI = [
    (S.CHIUSA, "Chiusa — c'è la firma del CQU"),
    (S.DA_VERIFICARE, "Da verificare — eseguita, manca la firma del CQU (entra nella coda del CQU)"),
    (S.DA_ESEGUIRE, "Da eseguire — manca la firma dell'esecutore (entra nella coda di chi esegue)"),
]

_REV3 = re.compile(r"rev\.?\s*3\b", re.IGNORECASE)


def stato_proposto(p: dict) -> str:
    """Lo stato che la scheda ha sulla carta, dalle firme lette dall'AI."""
    return S.CHIUSA if p.get("firma_cqu") else S.DA_VERIFICARE if p.get("firma_esecutore") else S.DA_ESEGUIRE


def aperta_sulla_carta(p: dict) -> bool:
    """Modulo Rev. 3 (quello con il CQU) senza la firma del CQU: trascritta entra nelle code del portale, va fatta
    per prima. Le Rev. 1 e Rev. 2 non hanno la casella CQU: sono moduli superati, non contano come aperte."""
    return bool(p) and bool(_REV3.search(p.get("revisione_modulo") or "")) and stato_proposto(p) != S.CHIUSA


def quasi_vuota(p: dict) -> bool:
    """L'AI non ha letto né articolo, né denominazione, né il testo: scansione da guardare a mano."""
    return bool(p) and not any(p.get(k) for k in ("articolo", "denominazione", "descrizione", "motivazione"))


def date_incoerenti(p: dict) -> set[str]:
    """Campi data del modulo da controllare: esecuzione prima della redazione, CQU prima dell'esecuzione.
    L'AI non segnala da sola i dubbi: una data che non torna è quasi sempre una cifra letta male."""
    r, e, q = p.get("data_redattore_iso"), p.get("data_esecutore_iso"), p.get("data_cqu_iso")
    out = set()
    if r and e and e < r:
        out.add("data_esecutore")
    if q and ((e and q < e) or (r and q < r)):
        out.add("data_cqu")
    return out


# Campo del modulo ← chiave della proposta AI.
DA_PROPOSTA = {
    "redattore_nome": "redattore", "denominazione": "denominazione", "esponente": "esp",
    "motivazione": "motivazione", "mod_attrezzatura": "attrezzatura_spuntata", "utensili": "attrezzatura_utensili",
    "mod_programma": "programma_spuntato", "programma": "programma", "mod_ciclo": "ciclo_spuntato",
    "ciclo_fasi": "ciclo_fasi", "descrizione": "descrizione", "metodo_controllo": "metodo_controllo",
    "data_redattore": "data_redattore_iso", "data_esecutore": "data_esecutore_iso",
    "eseguita_da_nome": "timbro_esecutore", "data_cqu": "data_cqu_iso", "verificata_da_nome": "timbro_cqu",
}
_DATA = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
_TA = {"rows": 3}
# Nomi delle firme: suggerisce le persone del portale; scelto un nome esatto, la SMO si collega a quella persona.
_PERSONA = forms.TextInput(attrs={"data-smo-suggerisci": "persona", "autocomplete": "off"})


class TrascrizioneForm(forms.Form):
    pn = forms.CharField(label="Articolo (P/N)", max_length=100)
    esponente = forms.CharField(label="ESP", max_length=20, required=False)
    denominazione = forms.CharField(max_length=200, required=False)
    redattore_nome = forms.CharField(label="Redattore (come scritto)", max_length=200, required=False, widget=_PERSONA)
    mod_attrezzatura = forms.BooleanField(label="Attrezzatura / Utensili", required=False)
    mod_programma = forms.BooleanField(label="Programma", required=False)
    mod_ciclo = forms.BooleanField(label="Ciclo – n° fasi", required=False)
    utensili = forms.CharField(label="Attrezzatura / utensili", max_length=300, required=False)
    programma = forms.CharField(max_length=120, required=False)
    ciclo_fasi = forms.CharField(label="Ciclo – n° fasi", max_length=200, required=False)
    motivazione = forms.CharField(label="Motivazione modifica", widget=forms.Textarea(attrs=_TA), required=False)
    descrizione = forms.CharField(label="Descrizione modifica", widget=forms.Textarea(attrs=_TA), required=False)
    metodo_controllo = forms.CharField(label="Metodo di controllo", widget=forms.Textarea(attrs=_TA), required=False)
    note = forms.CharField(label="Note e allegati", widget=forms.Textarea(attrs={"rows": 2}), required=False)
    data_redattore = forms.DateField(label="Data redattore", widget=_DATA, required=False)
    data_esecutore = forms.DateField(label="Data esecutore", widget=_DATA, required=False)
    eseguita_da_nome = forms.CharField(label="Esecutore (timbro o nome, se leggibile)", max_length=200, required=False, widget=_PERSONA)
    data_cqu = forms.DateField(label="Data CQU", widget=_DATA, required=False)
    verificata_da_nome = forms.CharField(label="CQU (timbro o nome, se leggibile)", max_length=200, required=False, widget=_PERSONA)
    stato = forms.ChoiceField(label="Stato sulla carta", choices=STATI)
    controllata = forms.BooleanField(
        label="Ho confrontato ogni campo con la scansione: quello che non si legge l'ho lasciato vuoto",
        required=True, error_messages={"required": "Conferma di aver controllato i campi sul PDF."})

    def clean(self):
        d = super().clean()
        if not any(d.get(k) for k in ("motivazione", "descrizione", "programma", "utensili", "ciclo_fasi")):
            raise forms.ValidationError("Sulla scheda non c'è niente di leggibile? Allora usa «Non da trascrivere».")
        oggi = timezone.localdate()
        for k in ("data_redattore", "data_esecutore", "data_cqu"):
            if d.get(k) and d[k] > oggi:
                self.add_error(k, "Data nel futuro.")
        if d.get("stato") == S.CHIUSA and not d.get("data_cqu"):
            self.add_error("data_cqu", "Per «Chiusa» serve la data del CQU scritta sulla scheda.")
        if d.get("stato") in (S.CHIUSA, S.DA_VERIFICARE) and not d.get("data_esecutore"):
            self.add_error("data_esecutore", "Per una scheda eseguita serve la data dell'esecutore scritta sulla scheda.")
        return d


def iniziali(c: SmoCartacea) -> tuple[dict, dict]:
    """Valori iniziali del modulo e, per ogni campo, da dove vengono: 'certo' (cartella/nome file), 'ai', 'dubbio'
    (l'AI stessa non è sicura) o '' (vuoto). Per una scheda già trascritta: i valori salvati."""
    if c.scheda_id:
        s = c.scheda
        val = {
            "pn": s.pn, "esponente": s.esponente, "denominazione": s.denominazione, "redattore_nome": s.redattore_nome,
            "mod_attrezzatura": s.mod_attrezzatura, "mod_programma": s.mod_programma, "mod_ciclo": s.mod_ciclo,
            "utensili": s.utensili, "programma": s.programma, "ciclo_fasi": s.ciclo_fasi,
            "motivazione": s.motivazione, "descrizione": s.descrizione, "metodo_controllo": s.metodo_controllo,
            "note": s.note, "eseguita_da_nome": s.eseguita_da_nome, "verificata_da_nome": s.verificata_da_nome,
            "data_redattore": _giorno(s.emessa_il), "data_esecutore": _giorno(s.eseguita_il),
            "data_cqu": _giorno(s.verificata_il), "stato": s.stato,
        }
        return val, {}
    p = c.proposta or {}
    dubbi = set(p.get("incerti") or [])
    val, fonte = {}, {}
    for campo, chiave in DA_PROPOSTA.items():
        v = p.get(chiave)
        if v in (None, ""):
            continue
        val[campo] = v
        fonte[campo] = "dubbio" if chiave.removesuffix("_iso") in dubbi else "ai"
    note = [x for x in (p.get("note"), f"Allegati: {p['allegati']}" if p.get("allegati") else "") if x]
    if note:
        val["note"] = "\n".join(note)
        fonte["note"] = "dubbio" if {"note", "allegati"} & dubbi else "ai"
    for campo in date_incoerenti(p):
        if campo in val:
            fonte[campo] = "dubbio"
    val["pn"], fonte["pn"] = c.pn, "certo"
    if c.programma:
        val["programma"], fonte["programma"] = c.programma, "certo"
        val["mod_programma"] = True
    elif val.get("programma"):
        fonte["programma"] = "dubbio"      # non c'è nel nome del file: lo dice solo l'AI
    val["stato"] = stato_proposto(p)
    return val, fonte


def _norm(v: str) -> str:
    return "".join(ch for ch in (v or "").upper() if ch.isalnum())


def _distanza(a: str, b: str) -> int:
    """Caratteri da cambiare, aggiungere o togliere per passare da ``a`` a ``b`` (Levenshtein)."""
    prima = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        riga = [i]
        for j, y in enumerate(b, 1):
            riga.append(min(prima[j] + 1, riga[j - 1] + 1, prima[j - 1] + (x != y)))
        prima = riga
    return prima[-1]


# Sulla calligrafia l'AI sbaglia spesso una o due cifre del P/N (4 letto 6, 1 letto 7): sotto questa soglia non è
# un'altra parte ma una lettura sbagliata, e l'avviso era solo rumore. Il P/N della cartella resta quello certo.
MAX_CIFRE_DIVERSE_PN = 2


# Programma: l'AI confonde spesso R/P e 0/O («R0» letto «P0» o «RO»): fino a 3 caratteri è una lettura sbagliata.
# Se uno contiene l'altro (più programmi scritti, o «Programma: …») non è un'altra scheda.
MAX_CARATTERI_DIVERSI_PROGRAMMA = 3


def _programma_diverso(letto: str, file: str) -> bool:
    return (letto != file and file not in letto and letto not in file
            and _distanza(letto, file) > MAX_CARATTERI_DIVERSI_PROGRAMMA)


def discordanze(c: SmoCartacea) -> list[str]:
    """Dove quello che l'AI legge sulla scheda non coincide con cartella o nome del file: lo decide chi trascrive."""
    p = c.proposta or {}
    out = []
    if p.get("articolo") and _distanza(_norm(p["articolo"]), _norm(c.pn)) > MAX_CIFRE_DIVERSE_PN:
        out.append(f"Sulla scheda l'AI legge l'articolo «{p['articolo']}», la cartella è «{c.pn}».")
    if p.get("programma") and c.programma and _programma_diverso(_norm(p["programma"]), _norm(c.programma)):
        out.append(f"Sulla scheda l'AI legge il programma «{p['programma']}», il nome del file dice «{c.programma}».")
    return out


def _giorno(dt):
    return timezone.localtime(dt).date() if dt else None


def _quando(d):
    """Il giorno scritto sulla scheda, a mezzogiorno (l'ora non c'è sulla carta)."""
    return timezone.make_aware(datetime.combine(d, time(12, 0))) if d else None


def _campi(d: dict) -> dict:
    stato = d["stato"]
    chiusa = stato == S.CHIUSA
    eseguita = stato in (S.CHIUSA, S.DA_VERIFICARE)
    return {
        "pn": d["pn"].strip().upper(), "esponente": d["esponente"].strip(), "denominazione": d["denominazione"].strip(),
        "redattore_nome": d["redattore_nome"].strip(),
        "mod_attrezzatura": d["mod_attrezzatura"], "mod_programma": d["mod_programma"], "mod_ciclo": d["mod_ciclo"],
        "utensili": d["utensili"].strip(), "programma": d["programma"].strip(), "ciclo_fasi": d["ciclo_fasi"].strip(),
        "motivazione": d["motivazione"].strip(), "descrizione": d["descrizione"].strip(),
        "metodo_controllo": d["metodo_controllo"].strip(), "note": d["note"].strip(),
        "stato": stato, "emessa_il": _quando(d["data_redattore"]),
        "eseguita_il": _quando(d["data_esecutore"]) if eseguita else None,
        "eseguita_da_nome": d["eseguita_da_nome"].strip() if eseguita else "",
        "verificata_il": _quando(d["data_cqu"]) if chiusa else None,
        "verificata_da_nome": d["verificata_da_nome"].strip() if chiusa else "",
        "esito_verifica": SMO.Esito.CONFORME if chiusa else "",
    }


def salva(c: SmoCartacea, d: dict, user, *, request=None) -> SMO:
    """Crea (o corregge) la SMO trascritta e la collega alla scansione. Evento e audit come per le altre SMO."""
    from . import services as sv

    from . import persone

    campi = _campi(d)
    campi.update(persone.collega(campi))   # nome scritto → persona del portale, solo se certo
    con_ai = bool(c.proposta)
    with transaction.atomic():
        c = SmoCartacea.objects.select_for_update().get(pk=c.pk)
        if c.scheda_id:
            smo = c.scheda
            for k, v in campi.items():
                setattr(smo, k, v)
            smo.save()
            sv.evento(smo, SmoEvento.Tipo.MODIFICATA, user, "Trascrizione corretta confrontando la scansione.")
            sv._audit(request, "smo_trascrizione_corretta", smo, percorso=c.percorso)
            return smo
        anno = (d.get("data_redattore") or (timezone.localtime(c.data_file).date() if c.data_file else None)
                or timezone.localdate()).year
        smo = SMO(**campi, anno=anno, progressivo=PROGRESSIVO_BASE + c.pk, numero=f"SMO-C-{c.pk:04d}",
                  origine=SMO.Origine.ALTRO)
        smo.save()
        sv.evento(smo, SmoEvento.Tipo.CREATA, user,
                  f"Trascritta dalla SMO cartacea {c.percorso}"
                  + (f" (proposta di {c.proposta_modello} controllata da {nome_utente(user)})." if con_ai else "."))
        c.scheda, c.trascritta_da, c.trascritta_il = smo, user, timezone.now()
        c.save(update_fields=["scheda", "trascritta_da", "trascritta_il"])
        sv._audit(request, "smo_trascritta", smo, percorso=c.percorso, proposta_ai=con_ai)
    return smo


def prossima(dopo: SmoCartacea | None = None):
    """La prossima scheda da trascrivere: dello stesso P/N, poi le aperte sulla carta con la proposta pronta, poi le
    altre pronte, poi il resto."""
    qs = SmoCartacea.objects.filter(presente=True, scheda__isnull=True, scartata_motivo="")
    if dopo is not None:
        qs = qs.exclude(pk=dopo.pk)
        stesso = qs.filter(pn=dopo.pn).order_by("nome_file").first()
        if stesso:
            return stesso
    pronte = qs.filter(proposta_il__isnull=False, proposta_errore="")
    return (pronte.filter(aperta_carta=True).order_by("pn", "nome_file").first()
            or pronte.order_by("pn", "nome_file").first() or qs.order_by("pn", "nome_file").first())
