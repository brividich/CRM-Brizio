"""Regola di superamento effettiva di un corso: una sola lettura per tutto il portale.

Prima ognuno leggeva la regola a modo suo: la chiusura d'aula usava il 90% se il corso non
aveva una regola, il completamento a mano e la lezione online nessuna soglia, l'attestato e il
MOD.040 niente. Con 3 corsi su 791 dotati di regola (analisi 10/12/2026) il risultato erano
completamenti «idonei» sotto l'80%.

Ordine, il primo che c'è vince:
1. **corso**: la regola di superamento del corso, se attiva;
2. **tipo**: la presenza minima e la verifica finale del tipo di corso (Tipi di corso);
3. **generale**: la presenza minima generale (Tipi di corso › corsi senza regola), 90% di base.

La verifica finale viene dal corso o dal tipo; il livello generale non la chiede.
"""
from __future__ import annotations

from dataclasses import dataclass

__all__ = ["RegolaEffettiva", "regola_effettiva", "presenza_minima_generale", "PRESENZA_GENERALE_BASE"]

PRESENZA_GENERALE_BASE = 90

FONTI = {
    "corso": "regola del corso",
    "tipo": "tipo di corso",
    "generale": "regola generale",
}


@dataclass(frozen=True)
class RegolaEffettiva:
    presenza_minima: int
    esame_finale: bool
    fonte: str  # "corso" | "tipo" | "generale"
    tipo_nome: str = ""

    @property
    def fonte_display(self) -> str:
        if self.fonte == "tipo" and self.tipo_nome:
            return f"tipo «{self.tipo_nome}»"
        return FONTI.get(self.fonte, self.fonte)

    @property
    def descrizione(self) -> str:
        testo = f"presenza minima {self.presenza_minima}%"
        if self.esame_finale:
            testo += " + verifica finale"
        return testo

    def as_snapshot(self) -> dict:
        """Per ``completion_rule_snapshot_json``: rileggere l'esito anni dopo con il criterio di allora."""
        return {"presenza_minima": self.presenza_minima, "esame": self.esame_finale, "fonte": self.fonte,
                **({"tipo": self.tipo_nome} if self.tipo_nome else {})}


def presenza_minima_generale() -> int:
    try:
        from ..models_formazione import AttestatoFormazioneConfig
        valore = AttestatoFormazioneConfig.get_instance().presenza_minima_generale
        return int(valore if valore is not None else PRESENZA_GENERALE_BASE)
    except Exception:  # noqa: BLE001 - configurazione illeggibile: vale la base, mai nessuna soglia
        return PRESENZA_GENERALE_BASE


def _regola_corso(corso):
    try:
        regola = corso.regola_superamento
    except Exception:  # noqa: BLE001 - RelatedObjectDoesNotExist
        return None
    if regola is None or not getattr(regola, "is_active", True):
        return None
    return regola


def regola_effettiva(corso) -> RegolaEffettiva:
    regola = _regola_corso(corso)
    if regola is not None:
        return RegolaEffettiva(int(regola.presenza_minima_percentuale or 0), bool(regola.richiede_esame_finale),
                               "corso")
    tipo = getattr(corso, "tipo", None) if getattr(corso, "tipo_id", None) else None
    if tipo is not None and (tipo.presenza_minima_pct is not None or tipo.richiede_esame_finale):
        presenza = tipo.presenza_minima_pct
        if presenza is None:
            presenza = presenza_minima_generale()
        return RegolaEffettiva(int(presenza), bool(tipo.richiede_esame_finale), "tipo", tipo.nome)
    return RegolaEffettiva(presenza_minima_generale(), False, "generale")
