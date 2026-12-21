"""Storia in azienda di una persona (21/12/2026): una sola linea del tempo.

Mette in ordine quello che la scheda tiene in riquadri separati: assunzione, prova e
cessazione, contratti, cambiamenti organizzativi e voci retributive. Contratti e
retribuzioni sono dati HR: chi chiama li passa solo se il permesso c'è.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

RAPPORTO, CONTRATTO, ORGANIZZAZIONE, RETRIBUZIONE = "rapporto", "contratto", "organizzazione", "retribuzione"
GRUPPI = ((RAPPORTO, "Assunzione e uscita"), (CONTRATTO, "Contratti e livelli"),
          (ORGANIZZAZIONE, "Reparto, ruolo e mansione"), (RETRIBUZIONE, "Retribuzione"))


@dataclass
class Evento:
    data: date
    gruppo: str
    titolo: str
    prima: str = ""
    dopo: str = ""
    al: date | None = None
    in_corso: bool = False
    programmato: bool = False
    autore: str = ""
    registrato_il: object = None
    voci: list = field(default_factory=list)


def _rapporto(aziendale) -> list[Evento]:
    if aziendale is None:
        return []
    prima, corrente = aziendale.data_prima_assunzione, aziendale.data_assunzione_ultima
    out = []
    if prima:
        out.append(Evento(prima, RAPPORTO, "Prima assunzione" if corrente and corrente != prima else "Assunzione"))
    if corrente and corrente != prima:
        out.append(Evento(corrente, RAPPORTO, "Assunzione corrente"))
    if aziendale.prova_data_inizio and aziendale.prova_data_fine:
        out.append(Evento(aziendale.prova_data_inizio, RAPPORTO, "Periodo di prova", al=aziendale.prova_data_fine))
    if aziendale.data_cessazione:
        out.append(Evento(aziendale.data_cessazione, RAPPORTO, "Cessazione del rapporto"))
    return out


def _contratti(contratti) -> list[Evento]:
    out, prec = [], None
    for c in sorted(contratti, key=lambda c: (c.data_inizio, c.created_at)):
        def descrivi(x):
            return " · ".join(p for p in (getattr(x, "tipologia_nome", "") or x.tipologia_contratto,
                                          x.codice_livello and f"livello {x.codice_livello}", x.qualifica_nome) if p)
        if prec is None:
            titolo = "Primo contratto registrato"
        elif c.tipologia_contratto != prec.tipologia_contratto:
            titolo = "Nuovo tipo di contratto"
        elif c.codice_livello != prec.codice_livello:
            titolo = "Cambio di livello"
        elif c.qualifica_nome != prec.qualifica_nome:
            titolo = "Cambio di qualifica"
        else:
            titolo = "Rinnovo del contratto"
        out.append(Evento(c.data_inizio, CONTRATTO, titolo, prima=descrivi(prec) if prec else "", dopo=descrivi(c),
                          al=c.data_fine, in_corso=c.is_in_corso, programmato=c.is_programmato))
        prec = c
    return out


def _organizzazione(cambiamenti) -> list[Evento]:
    out = []
    for c in cambiamenti:
        autore = (c.created_by.get_full_name() or c.created_by.username) if c.created_by else ""
        out.append(Evento(c.data_effetto, ORGANIZZAZIONE, c.get_tipo_display(), prima=c.valore_precedente or "(vuoto)",
                          dopo=c.valore_nuovo or "(vuoto)", al=c.data_fine, programmato=c.is_programmato,
                          in_corso=c.data_fine is None and not c.is_programmato, autore=autore,
                          registrato_il=c.created_at))
    return out


def _retribuzioni(mesi) -> list[Evento]:
    """``mesi`` = [(data, voci)] della scheda: contano solo le voci fisse cambiate rispetto a prima."""
    out = []
    for data, voci in mesi:
        cambiate = [v for v in voci if v.categoria == "fisso" and v.is_changed and v.importo_precedente is not None]
        if cambiate:
            out.append(Evento(data, RETRIBUZIONE, "Voci fisse della retribuzione", voci=cambiate))
    return out


def storia(*, aziendale=None, contratti=(), cambiamenti=(), retribuzioni=()) -> list[Evento]:
    """Eventi dal più recente; a parità di data l'assunzione sta sotto a ciò che ne è seguito."""
    ordine = {g: i for i, (g, _nome) in enumerate(GRUPPI)}
    eventi = [*_rapporto(aziendale), *_contratti(contratti), *_organizzazione(cambiamenti), *_retribuzioni(retribuzioni)]
    return sorted(eventi, key=lambda e: (e.data, ordine[e.gruppo]), reverse=True)


def gruppi_presenti(eventi) -> list[tuple[str, str, int]]:
    return [(g, nome, n) for g, nome in GRUPPI if (n := sum(1 for e in eventi if e.gruppo == g))]
