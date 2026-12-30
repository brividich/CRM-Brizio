"""Termini e apertura delle CAR (MT CN 11 §5.3) dalla regola generale e dalle eccezioni per cliente o ente."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import timedelta

from django.utils import timezone

from ..models import AuditEsterno, AzioneCorrettivaAudit, RegolaCAR
from .audit_automation import aggiungi_mesi

GRAVITA_MAGGIORE = "MAGGIORE"


@dataclass(frozen=True)
class Regola:
    """Regola già risolta: i campi vuoti dell'eccezione hanno preso il valore della regola generale."""

    nome: str
    termini: dict  # contenimento/analisi/chiusura -> (valore, unità) o None
    decorrenza: str
    apertura: str

    def scadenza(self, termine: str, partenza):
        durata = self.termini.get(termine)
        return aggiungi(partenza, *durata) if durata else None

    def apre_da_sola(self, gravita: str) -> bool:
        return self.apertura == RegolaCAR.APRE_SEMPRE or (
            self.apertura == RegolaCAR.APRE_MAGGIORI and gravita == GRAVITA_MAGGIORE)


def aggiungi(partenza, valore: int, unita: str):
    if unita == RegolaCAR.MESI:
        return aggiungi_mesi(partenza, valore)
    if unita == RegolaCAR.LAVORATIVI:
        from core.calendario_it import festivi_tra, is_lavorativo

        # Finestra larga: weekend, festivi e chiusure non superano mai il triplo dei giorni più due mesi.
        festivi = festivi_tra(partenza, partenza + timedelta(days=valore * 3 + 60))
        giorno = partenza
        while valore > 0:
            giorno += timedelta(days=1)
            if is_lavorativo(giorno, festivi):
                valore -= 1
        return giorno
    return partenza + timedelta(days=valore)


def durata_testo(durata) -> str:
    if not durata:
        return "—"
    valore, unita = durata
    singolare = {RegolaCAR.GIORNI: "giorno", RegolaCAR.LAVORATIVI: "giorno lavorativo", RegolaCAR.MESI: "mese"}
    return f"{valore} {singolare[unita] if valore == 1 else dict(RegolaCAR.UNITA_CHOICES)[unita]}"


def generale() -> RegolaCAR:
    """La regola generale salvata, oppure quella della MT CN 11: analisi in 1 mese, chiusura in 3, dalla richiesta."""
    return RegolaCAR.objects.filter(ente="").first() or RegolaCAR(
        analisi_valore=1, analisi_unita=RegolaCAR.MESI, chiusura_valore=3, chiusura_unita=RegolaCAR.MESI,
        decorrenza=RegolaCAR.DA_RICHIESTA, apertura=RegolaCAR.APRE_MANUALE)


def risolvi(eccezione: RegolaCAR | None, base: RegolaCAR | None = None) -> Regola:
    base = base or generale()
    fonti = [eccezione, base] if eccezione is not None else [base]
    termini = {}
    for t in RegolaCAR.TERMINI:
        termini[t] = next(((getattr(r, f"{t}_valore"), getattr(r, f"{t}_unita")) for r in fonti
                           if getattr(r, f"{t}_valore")), None)
    return Regola(nome=str(eccezione or base), termini=termini,
                  decorrenza=next((r.decorrenza for r in fonti if r.decorrenza), RegolaCAR.DA_RICHIESTA),
                  apertura=next((r.apertura for r in fonti if r.apertura), RegolaCAR.APRE_MANUALE))


def _parole(testo: str) -> str:
    return f" {' '.join(re.findall(r'[^\W_]+', (testo or '').casefold()))} "


def per_ente(ente: str) -> Regola:
    """L'eccezione il cui nome compare per intero in ``ente`` (la più lunga), altrimenti la regola generale."""
    cercato = _parole(ente)
    adatte = [r for r in RegolaCAR.objects.exclude(ente="") if _parole(r.ente).strip() and _parole(r.ente) in cercato]
    return risolvi(max(adatte, key=lambda r: len(_parole(r.ente))) if adatte else None)


def audit_di(voce) -> AuditEsterno | None:
    """L'audit con verbale (cliente, ente o Self Audit LPT) da cui nasce la voce MOD.174."""
    ct = voce.content_type if voce.content_type_id else None
    if ct and (ct.app_label, ct.model) == ("sistema_gestione", "auditesterno"):
        return AuditEsterno.objects.filter(pk=voce.object_id).first()
    return None


def per_voce(voce) -> Regola:
    audit = audit_di(voce)
    return per_ente(audit.ente if audit else voce.fonte)


def applica(car: AzioneCorrettivaAudit, regola: Regola | None = None) -> None:
    """Fissa i termini della CAR che si sta aprendo; quelli già indicati a mano restano."""
    regola = regola or per_voce(car.registro)
    partenza = car.data_richiesta
    if regola.decorrenza == RegolaCAR.DA_RILIEVO and car.registro.data_apertura:
        partenza = min(car.registro.data_apertura, car.data_richiesta)
    car.regola_nome = regola.nome
    car.contenimento_entro = car.contenimento_entro or regola.scadenza("contenimento", partenza)
    car.analisi_entro = car.analisi_entro or regola.scadenza("analisi", partenza)
    car.chiusura_entro = regola.scadenza("chiusura", partenza)


def concordata_valida(car: AzioneCorrettivaAudit, entro, *, da_ente: bool) -> bool:
    """La data già nel MOD.174 diventa «Chiusura richiesta entro» se non supera i termini (libera se la chiede l'ente)."""
    return bool(entro and entro >= car.data_richiesta and (da_ente or entro <= car.termine_regola))


def apri_se_prevista(voce, *, gravita: str, utente=None) -> AzioneCorrettivaAudit | None:
    """Apre la CAR di una NC appena registrata, se la regola lo prevede e c'è un responsabile."""
    from gestione_specifiche.registro_ofi import car_collegata, registra_evento

    if voce.tipo != "NC" or voce.is_chiuso or not voce.responsabile_id or car_collegata(voce) is not None:
        return None
    regola = per_voce(voce)
    if not regola.apre_da_sola(gravita):
        return None
    audit = audit_di(voce)
    da_ente = bool(audit and not audit.is_self)
    car = AzioneCorrettivaAudit(registro=voce, data_richiesta=timezone.localdate(), responsabile=voce.responsabile,
                                origine_esterna=da_ente)
    applica(car, regola)
    if concordata_valida(car, voce.data_richiesta, da_ente=da_ente):
        car.scadenza_concordata = voce.data_richiesta
    car.save()
    voce.data_richiesta = car.scadenza_chiusura
    voce.save(update_fields=["data_richiesta", "updated_at"])
    registra_evento(voce, "MODIFICA", utente=utente, nota=f"CAR aperta in automatico ({regola.nome})")
    return car
