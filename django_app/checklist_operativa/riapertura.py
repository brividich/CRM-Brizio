"""Riapertura dopo una chiusura: chi riaccende cosa, entro quando (richiesta HSE del 28/12/2026).

Ogni mansione «Da riaccendere» genera una ``Riaccensione`` insieme alla voce di spegnimento. Chi conferma
lo spegnimento se ne prende carico o la delega; il delegato deve accettare. Le voci mai confermate restano
visibili come «da verificare»: al rientro nessuno sa se l'impianto è acceso o spento, e va detto.

Le assenze si leggono da Assenze e servono solo a dire «risulta assente»: mai il tipo (può essere malattia).
"""
from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date, datetime, time, timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import ChecklistImpostazioni, ChiusuraEvento, ChiusuraInvio, ChiusuraVoce, Riaccensione
from .services import ChecklistStatoError, dipendente_di

logger = logging.getLogger(__name__)

PROMEMORIA_PRIMA_MIN = 60  # la mattina del rientro l'avviso arriva almeno un'ora prima dell'orario
GIORNI = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]


def path_riapertura(evento) -> str:
    return f"/checklist-operativa/riapertura/?evento={evento.pk}"


def testo_limite(r) -> str:
    if not r.limite:
        return ""
    locale = timezone.localtime(r.limite)
    return f"{GIORNI[locale.weekday()]} {locale:%d/%m} entro le {locale:%H:%M}"


# ── Nascita ──────────────────────────────────────────────────────────────────

def giorno_riapertura(data_fine: date | None) -> date | None:
    """Primo giorno lavorativo dopo la fine della chiusura.

    Non conta le chiusure aziendali di Assenze: la chiusura è questa, e la sua fine la dice chi la crea.
    """
    from core.calendario_it import festivi_tra, is_lavorativo

    if not data_fine:
        return None
    festivi = festivi_tra(data_fine, data_fine + timedelta(days=30), chiusure=False)
    giorno = data_fine + timedelta(days=1)
    while not is_lavorativo(giorno, festivi):
        giorno += timedelta(days=1)
    return giorno


def crea_riaccensioni(evento: ChiusuraEvento, templates) -> int:
    """Una riaccensione per ogni voce generata da una mansione «Da riaccendere»."""
    per_id = {t.pk: t for t in templates if t.da_riaccendere}
    if not per_id:
        return 0
    voci = ChiusuraVoce.objects.filter(evento=evento, template_id__in=per_id, riaccensione__isnull=True)
    nuove = [
        Riaccensione(
            voce=v, responsabile_id=v.responsabile_id, testo=per_id[v.template_id].riaccensione_testo,
            anticipo_min=per_id[v.template_id].riaccensione_anticipo_min,
        )
        for v in voci
    ]
    Riaccensione.objects.bulk_create(nuove)
    return len(nuove)


def riaccensione_di(voce) -> Riaccensione | None:
    try:
        return voce.riaccensione
    except Riaccensione.DoesNotExist:
        return None


# ── Lettura ──────────────────────────────────────────────────────────────────

def _queryset(evento=None):
    qs = Riaccensione.objects.select_related(
        "voce", "voce__evento", "voce__responsabile", "voce__confermato_da",
        "responsabile", "delega_a", "delegata_da", "fatta_da",
    )
    return qs.filter(voce__evento=evento) if evento is not None else qs


def _filtro_aperte():
    """Le riaccensioni ancora da fare: non fatte e non «rimaste accese»."""
    return Q(fatta=False) & ~Q(voce__confermato=True, voce__esito=ChiusuraVoce.ESITO_NON_SERVE)


def assenze_il(giorno: date | None, persone_id) -> dict[int, str]:
    """``{id: "assente" | "in_parte"}`` per chi ha un'assenza confermata quel giorno."""
    ids = {i for i in persone_id if i}
    if not giorno or not ids:
        return {}
    from assenze.availability import disponibilita_per_anagrafica

    out = {}
    # La funzione confronta con la mezzanotte: chiedendo solo quel giorno, un permesso dalle 8 non si vedrebbe.
    trovate = disponibilita_per_anagrafica(ids, giorno, giorno + timedelta(days=1), includi_pendenti=False)
    for aid, righe in trovate.items():
        righe = [r for r in righe if r["data_inizio"] <= giorno <= r["data_fine"]]
        if not righe:
            continue
        out[aid] = "in_parte" if all(r.get("parziale") for r in righe) else "assente"
    return out


def annota_riaccensioni(righe: list[Riaccensione], adesso=None) -> list[Riaccensione]:
    """Aggiunge ``quando``, ``ritardo``, ``assenza`` e ``scoperta`` per la pagina."""
    adesso = adesso or timezone.now()
    per_giorno: dict[date, set[int]] = defaultdict(set)
    for r in righe:
        if r.aperta and r.limite and r.responsabile_id:
            per_giorno[timezone.localdate(r.limite)].add(r.responsabile_id)
    assenze = {g: assenze_il(g, ids) for g, ids in per_giorno.items()}
    for r in righe:
        r.quando = testo_limite(r)
        r.ritardo = bool(r.aperta and r.limite and adesso > r.limite)
        giorno = timezone.localdate(r.limite) if r.limite else None
        r.assenza = assenze.get(giorno, {}).get(r.responsabile_id, "") if r.aperta else ""
        r.scoperta = r.aperta and (r.responsabile_id is None or r.assenza == "assente")
    return righe


def evento_riapertura(evento_id=None) -> ChiusuraEvento | None:
    """La riapertura da mostrare: la prossima (o la più recente) con riaccensioni ancora da fare."""
    con_righe = ChiusuraEvento.objects.filter(voci__riaccensione__isnull=False)
    if evento_id:
        return ChiusuraEvento.objects.filter(pk=evento_id).first()
    aperte = con_righe.filter(pk__in=_queryset().filter(_filtro_aperte()).values("voce__evento_id"))
    return (aperte.order_by("-data_inizio", "-pk").first() or con_righe.order_by("-data_inizio", "-pk").first())


def contesto_riapertura(evento, dipendente, gestore: bool) -> dict:
    righe = annota_riaccensioni(list(_queryset(evento))) if evento else []
    righe.sort(key=lambda r: (r.limite is None, r.limite or timezone.now(), r.voce.ordine, r.pk))
    for r in righe:
        mia = dipendente is not None and r.responsabile_id == dipendente.pk
        r.mia = mia
        r.delega_mia = dipendente is not None and r.delega_a_id == dipendente.pk
        r.puo_delegare = r.aperta and (mia or gestore)
        r.puo_prendere = r.aperta and dipendente is not None and not mia and not r.delega_mia and r.scoperta
        r.puo_annullare = r.fatta and (gestore or (dipendente is not None and r.fatta_da_id == dipendente.pk))
    aperte = [r for r in righe if r.aperta]
    fatte = [r for r in righe if r.stato == Riaccensione.STATO_FATTA]
    scoperte = [r for r in aperte if r.scoperta]
    return {
        "righe": righe,
        "scoperte": scoperte,
        "da_verificare": [r for r in aperte if not r.scoperta and r.stato == Riaccensione.STATO_DA_VERIFICARE],
        "da_fare": [r for r in aperte if not r.scoperta and r.stato == Riaccensione.STATO_DA_FARE],
        "fatte": fatte,
        "accese": [r for r in righe if r.stato == Riaccensione.STATO_ACCESA],
        "n_aperte": len(aperte),
        "percentuale": round(len(fatte) * 100 / (len(fatte) + len(aperte))) if fatte or aperte else 0,
    }


# ── Azioni ───────────────────────────────────────────────────────────────────

def _bloccata(pk: int) -> Riaccensione:
    Riaccensione.objects.select_for_update().get(pk=pk)
    return _queryset().get(pk=pk)


def _assert_aperta(r: Riaccensione) -> None:
    if not r.aperta:
        raise ChecklistStatoError("È già stata chiusa da qualcun altro: ricarica la pagina.")


def _avvisa(persone, testo: str, evento, *, mail_oggetto: str = "") -> None:
    """Notifica (e mail, se c'è l'oggetto). Un avviso che non parte non annulla l'azione."""
    from .scadenze import _mail, _notifica

    persone = [p for p in persone if p is not None]
    if not persone:
        return
    try:
        _notifica(persone, "checklist", testo, evento, path=path_riapertura(evento))
        if mail_oggetto:
            _mail(evento, ChiusuraInvio.TIPO_DELEGA, mail_oggetto, testo, persone,
                  path=path_riapertura(evento), pulsante="Apri la riapertura")
    except Exception:  # noqa: BLE001
        logger.exception("Checklist: avviso di riapertura non partito (evento %s)", evento.pk)


def _controlla_delegato(r: Riaccensione, delegato) -> None:
    if delegato is None:
        raise ChecklistStatoError("Scegli il collega a cui delegare la riaccensione.")
    if delegato.pk == r.responsabile_id:
        raise ChecklistStatoError(f"{delegato} ha già in carico questa riaccensione: scegli un altro collega.")
    if r.limite:
        giorno = timezone.localdate(r.limite)
        if assenze_il(giorno, [delegato.pk]).get(delegato.pk) == "assente":
            raise ChecklistStatoError(f"{delegato} risulta assente il {giorno:%d/%m}: scegli un altro collega.")


def scegli_chi_riaccende(voce, dipendente, scelta: str, *, delegato=None, nota: str = "", entro=None) -> str:
    """Alla conferma dello spegnimento: «me ne occupo io» o «delego». Ritorna la frase per il messaggio.

    Va chiamata nella stessa transazione della conferma: se la delega non è valida non si conferma nulla.
    """
    r = _bloccata(voce.riaccensione.pk)
    if scelta not in ("io", "delega"):
        raise ChecklistStatoError("Indica chi la riaccende al rientro.")
    r.nota = (nota or "").strip()[:500]
    if entro and entro != r.limite:
        r.entro_il = entro
        r.azzera_avvisi()
    r.responsabile = dipendente
    r.delega_a = None
    if scelta == "io":
        r.delegata_da = None
        r.save()
        quando = testo_limite(r)
        return "La riaccensione è in carico a te" + (f": {quando}." if quando else ".")
    _controlla_delegato(r, delegato)
    _proponi_delega(r, dipendente, delegato)
    return f"Richiesta mandata a {delegato}: finché non accetta, la riaccensione resta a te."


def _proponi_delega(r: Riaccensione, da, delegato) -> None:
    r.delega_a, r.delegata_da = delegato, da
    r.save()
    evento, quando = r.voce.evento, testo_limite(r)
    testo = (f"{da or 'Chi gestisce la checklist'} ti chiede di occuparti al rientro di: «{r.titolo}»"
             + (f" ({quando})" if quando else "") + f". Chiusura «{evento.nome}».\n"
             + (f"Nota: {r.nota}\n" if r.nota else "") + "Apri la pagina e scegli «Accetto» o «Non posso».")
    transaction.on_commit(lambda: _avvisa([delegato], testo, evento, mail_oggetto=f"Ti viene chiesto: {r.titolo[:80]}"))


@transaction.atomic
def delega(pk: int, da, delegato, nota: str = "") -> Riaccensione:
    r = _bloccata(pk)
    _assert_aperta(r)
    _controlla_delegato(r, delegato)
    if nota.strip():
        r.nota = nota.strip()[:500]
    _proponi_delega(r, da, delegato)
    return r


@transaction.atomic
def rispondi_delega(pk: int, dipendente, accetta: bool) -> Riaccensione:
    r = _bloccata(pk)
    _assert_aperta(r)
    if dipendente is None or r.delega_a_id != dipendente.pk:
        raise ChecklistStatoError("Questa richiesta non è più rivolta a te: ricarica la pagina.")
    da_avvisare = {p.pk: p for p in (r.delegata_da, r.responsabile) if p is not None and p.pk != dipendente.pk}
    r.delega_a = None
    if accetta:
        r.responsabile = dipendente
        r.azzera_avvisi()
    else:
        r.delegata_da = None
    r.save()
    esito = "ha accettato" if accetta else "NON può occuparsi di"
    testo = f"Riapertura «{r.voce.evento.nome}»: {dipendente} {esito} «{r.titolo}»."
    if not accetta:
        testo += f" Resta a {r.responsabile}: delega un altro collega." if r.responsabile_id else " È scoperta."
    transaction.on_commit(lambda: _avvisa(da_avvisare.values(), testo, r.voce.evento,
                                          mail_oggetto="" if accetta else f"Delega non accettata: {r.titolo[:80]}"))
    return r


@transaction.atomic
def prendi_in_carico(pk: int, dipendente) -> Riaccensione:
    """«Me ne occupo io» su una riaccensione scoperta."""
    r = _bloccata(pk)
    _assert_aperta(r)
    annota_riaccensioni([r])
    if not r.scoperta:
        raise ChecklistStatoError(f"Se ne occupa già {r.responsabile}: ricarica la pagina.")
    prima = [p for p in (r.responsabile, r.delega_a) if p is not None and p.pk != dipendente.pk]
    r.responsabile, r.delega_a, r.delegata_da = dipendente, None, None
    r.azzera_avvisi()
    r.save()
    testo = f"Riapertura «{r.voce.evento.nome}»: di «{r.titolo}» se ne occupa {dipendente}."
    transaction.on_commit(lambda: _avvisa(prima, testo, r.voce.evento))
    return r


@transaction.atomic
def segna_riaccesa(pk: int, dipendente) -> Riaccensione:
    """Chiunque può segnarla: al rientro la fa chi arriva per primo. Resta scritto chi."""
    r = _bloccata(pk)
    _assert_aperta(r)
    r.fatta, r.fatta_da, r.fatta_il, r.delega_a = True, dipendente, timezone.now(), None
    r.save()
    evento = r.voce.evento
    if r.responsabile_id and r.responsabile_id != dipendente.pk:
        altro = r.responsabile
        transaction.on_commit(lambda: _avvisa(
            [altro], f"Riapertura «{evento.nome}»: «{r.titolo}» l'ha già fatta {dipendente}.", evento))
    if not _queryset(evento).filter(_filtro_aperte()).exists():
        transaction.on_commit(lambda: _avvisa_creatore(
            evento, f"Riapertura «{evento.nome}» completa: tutto riacceso."))
    return r


@transaction.atomic
def annulla_riaccesa(pk: int) -> Riaccensione:
    r = _bloccata(pk)
    if not r.fatta:
        raise ChecklistStatoError("Non risulta riaccesa: ricarica la pagina.")
    r.fatta, r.fatta_da, r.fatta_il = False, None, None
    r.azzera_avvisi()
    r.save()
    return r


@transaction.atomic
def sposta_riapertura(evento_id: int, giorno: date, ora: time) -> ChiusuraEvento:
    """Cambia giorno e ora del rientro: gli orari scelti a mano si spostano insieme, gli avvisi ripartono."""
    evento = ChiusuraEvento.objects.select_for_update().get(pk=evento_id)
    tz = timezone.get_current_timezone()
    nuovo = timezone.make_aware(datetime.combine(giorno, ora), tz)
    vecchio = (timezone.make_aware(datetime.combine(evento.riapertura_il, evento.riapertura_ora), tz)
               if evento.riapertura_il else None)
    if vecchio == nuovo:
        return evento
    evento.riapertura_il, evento.riapertura_ora = giorno, ora
    evento.save(update_fields=["riapertura_il", "riapertura_ora"])
    for r in Riaccensione.objects.filter(voce__evento=evento, fatta=False):
        if r.entro_il and vecchio:
            r.entro_il += nuovo - vecchio
        r.azzera_avvisi()
        r.save()
    return evento


def _avvisa_creatore(evento, testo: str) -> None:
    from core.notifiche import invia_notifica

    from .services import legacy_id_di

    try:
        if evento.creato_da_id:
            invia_notifica(legacy_id_di(evento.creato_da), "checklist", testo[:500], path_riapertura(evento))
    except Exception:  # noqa: BLE001
        logger.exception("Checklist: notifica a chi ha creato la chiusura non inviata")


# ── Avvisi automatici (stesso giro ogni 10 minuti delle voci con data) ────────

def giorno_preavviso(evento) -> date | None:
    """L'ultimo giorno di lavoro prima del rientro: non oltre l'inizio della chiusura."""
    from core.calendario_it import festivi_tra, is_lavorativo

    if not evento.riapertura_il:
        return None
    giorno = min(evento.data_inizio, evento.riapertura_il - timedelta(days=1))
    festivi = festivi_tra(giorno - timedelta(days=20), giorno, chiusure=False)
    for _ in range(20):
        if is_lavorativo(giorno, festivi):
            break
        giorno -= timedelta(days=1)
    return giorno


def _destinatari(r) -> list:
    return [p for p in (r.responsabile, r.delega_a) if p is not None]


def _manda_elenco(evento, righe, oggetto: str, apertura: str) -> None:
    """Una sola mail e una sola notifica a persona, con tutte le sue riaccensioni."""
    from .scadenze import _mail, _notifica

    per_persona: dict[int, tuple] = {}
    for r in righe:
        for p in _destinatari(r):
            per_persona.setdefault(p.pk, (p, []))[1].append(r)
    for persona, sue in per_persona.values():
        elenco = "\n".join(
            f"- {r.titolo} ({testo_limite(r)})"
            + (" · lo spegnimento non è mai stato confermato: controlla se è acceso" if not r.voce.confermato else "")
            + (" · delega che aspetta la tua risposta" if r.delega_a_id == persona.pk else "")
            + (f" · nota: {r.nota}" if r.nota else "")
            for r in sue)
        testo = f"{apertura}\n{elenco}\nChiusura «{evento.nome}». Appena fatto premi «Riacceso» nel portale; se non puoi, «Delega»."
        _notifica([persona], "checklist", testo, evento, path=path_riapertura(evento))
        _mail(evento, ChiusuraInvio.TIPO_RIAPERTURA, oggetto, testo, [persona],
              path=path_riapertura(evento), pulsante="Apri la riapertura", n_voci=len(sue))


def _allarme(r, cfg, adesso) -> None:
    from core.telegram import invia

    from .scadenze import TIPO_NOTIFICA_ALLARME, _indirizzo, _mail, _notifica, _teams, destinatari_allarme

    evento = r.voce.evento
    persone, indirizzi = destinatari_allarme(r.voce, cfg, persone=_destinatari(r))
    ritardo = int((adesso - r.limite).total_seconds() // 60)
    oggetto = f"[ALLARME] Riapertura: «{r.titolo[:80]}» non confermata"
    testo = (f"ALLARME: «{r.titolo}» andava fatto {testo_limite(r)} e dopo {ritardo} minuti non è confermato.\n"
             f"Riapertura dopo «{evento.nome}». Se ne occupa: {r.responsabile or 'nessuno'}.\n"
             "Controlla subito sul posto, poi premi «Riacceso» nel portale: l'allarme si ferma.")
    path = path_riapertura(evento)
    _notifica(persone, TIPO_NOTIFICA_ALLARME, testo, evento, path=path)
    _mail(evento, ChiusuraInvio.TIPO_RIAPERTURA_ALLARME, oggetto, testo, persone, indirizzi, allarme=True,
          path=path, fascia="ALLARME: riaccensione non confermata", pulsante="Apri la riapertura")
    _teams(cfg, oggetto, testo, [i for i in [_indirizzo(p) for p in persone] + indirizzi if i], evento, path=path)
    if cfg.telegram_attivo:  # mai nomi di persone: il testo esce dall'azienda
        invia(f"ALLARME riapertura «{evento.nome}»\n{r.titolo}\nAndava fatto {testo_limite(r)}: "
              f"non confermato da {ritardo} min.\nConferma nel portale: Checklist chiusura › Riapertura.")


def controlla_riaperture(adesso=None) -> dict:
    """Preavviso l'ultimo giorno di lavoro, promemoria la mattina del rientro, sollecito e ALLARME."""
    adesso = adesso or timezone.now()
    esito = {"preavvisi": 0, "promemoria": 0, "solleciti": 0, "allarmi": 0}
    cfg = ChecklistImpostazioni.carica()
    if not cfg.scadenze_attive:
        return esito
    locale = timezone.localtime(adesso)
    oggi = locale.date()
    per_evento: dict[int, list] = defaultdict(list)
    # Una riapertura di oltre una settimana fa non riparte ad avvisare (es. chiusure già vecchie al primo giro).
    for r in _queryset().filter(_filtro_aperte(), voce__evento__riapertura_il__gte=oggi - timedelta(days=7)):
        per_evento[r.voce.evento_id].append(r)
    for righe in per_evento.values():
        evento = righe[0].voce.evento
        try:
            esito["preavvisi"] += _giro_preavviso(evento, righe, cfg, adesso, locale)
            esito["promemoria"] += _giro_promemoria(evento, righe, cfg, adesso)
            esito["solleciti"] += _giro_solleciti(evento, righe, cfg, adesso)
        except Exception:  # noqa: BLE001 - una chiusura rotta non ferma le altre
            logger.exception("Checklist: avvisi di riapertura non partiti (evento %s)", evento.pk)
        for r in righe:
            try:
                esito["allarmi"] += _giro_allarme(r, cfg, adesso)
            except Exception:  # noqa: BLE001
                logger.exception("Checklist: allarme di riaccensione non partito (%s)", r.pk)
    return esito


def _segna(righe, campo: str, adesso) -> int:
    Riaccensione.objects.filter(pk__in=[r.pk for r in righe]).update(**{campo: adesso})
    for r in righe:
        setattr(r, campo, adesso)
    return len(righe)


def _inizio_promemoria(r, cfg):
    """Alle ore del promemoria del giorno, ma sempre almeno un'ora prima dell'orario."""
    limite = timezone.localtime(r.limite)
    mattina = timezone.make_aware(datetime.combine(limite.date(), cfg.ora_promemoria), timezone.get_current_timezone())
    return min(mattina, r.limite - timedelta(minutes=PROMEMORIA_PRIMA_MIN))


def _giro_preavviso(evento, righe, cfg, adesso, locale) -> int:
    giorno = giorno_preavviso(evento)
    if giorno is None or locale.date() != giorno or locale.time() < cfg.ora_promemoria:
        return 0
    da_avvisare = [r for r in righe if r.preavviso_il is None and r.limite and adesso < _inizio_promemoria(r, cfg)]
    if da_avvisare:
        _manda_elenco(evento, da_avvisare, f"Al rientro tocca a te: {evento.nome}",
                      f"Alla riapertura di {GIORNI[evento.riapertura_il.weekday()]} {evento.riapertura_il:%d/%m} "
                      "tocca a te riaccendere:")
    return _segna(da_avvisare, "preavviso_il", adesso)


def _giro_promemoria(evento, righe, cfg, adesso) -> int:
    ora = [r for r in righe if r.promemoria_il is None and r.limite and _inizio_promemoria(r, cfg) <= adesso < r.limite]
    if ora:
        _manda_elenco(evento, ora, f"Riapertura: {len(ora)} da riaccendere", "Oggi si riapre. Da riaccendere:")
    return _segna(ora, "promemoria_il", adesso)


def _giro_solleciti(evento, righe, cfg, adesso) -> int:
    allarme = timedelta(minutes=cfg.riapertura_allarme_min)
    tardi = [r for r in righe if r.sollecito_il is None and r.limite
             and r.limite + timedelta(minutes=cfg.riapertura_sollecito_min) <= adesso < r.limite + allarme]
    if tardi:
        _manda_elenco(evento, tardi, "Riapertura: non risulta ancora riacceso",
                      "L'orario è passato e non risulta ancora riacceso:")
    return _segna(tardi, "sollecito_il", adesso)


def _giro_allarme(r, cfg, adesso) -> int:
    if not r.limite or adesso < r.limite + timedelta(minutes=cfg.riapertura_allarme_min):
        return 0
    if r.allarmi_n >= max(1, cfg.allarme_max):
        return 0
    if r.allarme_il and not (cfg.allarme_ripeti_min and adesso >= r.allarme_il + timedelta(minutes=cfg.allarme_ripeti_min)):
        return 0
    _allarme(r, cfg, adesso)
    r.allarme_il, r.allarmi_n = adesso, r.allarmi_n + 1
    r.save(update_fields=["allarme_il", "allarmi_n"])
    return 1


def sollecita_riapertura(evento) -> int:
    """«Sollecita» di chi gestisce: quante riaccensioni erano ancora aperte."""
    righe = list(_queryset(evento).filter(_filtro_aperte()))
    _manda_elenco(evento, righe, f"Riapertura «{evento.nome}»: da riaccendere", "Al rientro tocca a te riaccendere:")
    return len(righe)


def allarmi_riapertura_per(legacy_user_id) -> list[Riaccensione]:
    """Riaccensioni in allarme che riguardano la persona, per la striscia rossa di tutte le pagine."""
    if not legacy_user_id:
        return []
    righe = list(_queryset().filter(_filtro_aperte(), allarme_il__isnull=False).order_by("allarme_il")[:20])
    if not righe:  # il caso di tutti i giorni: una query sola
        return []
    if ChecklistImpostazioni.carica().allarme_altri.filter(utente_id=legacy_user_id).exists():
        return righe[:5]
    return [r for r in righe if any(p.utente_id == legacy_user_id for p in _destinatari(r))][:5]


def righe_mie_attivita(request, limite: int) -> list[dict]:
    """«Le mie attività»: deleghe a cui rispondere e riaccensioni a proprio carico."""
    from django.urls import reverse

    dipendente = dipendente_di(request)
    if dipendente is None:
        return []
    oggi = timezone.localdate()
    qs = (_queryset().filter(_filtro_aperte()).filter(Q(responsabile=dipendente) | Q(delega_a=dipendente))
          .filter(Q(voce__confermato=True) | Q(voce__evento__riapertura_il__lte=oggi))[:limite])
    out = []
    for r in qs:
        delega = r.delega_a_id == dipendente.pk
        quando = testo_limite(r)
        riga = {
            "code": "Delega" if delega else "Rientro",
            "title": r.titolo[:140],
            "meta": f"{r.voce.evento.nome}" + (f" · {quando}" if quando else "")
                    + (f" · te lo chiede {r.delegata_da}" if delega and r.delegata_da_id else ""),
            "status": "Da accettare" if delega else "Da riaccendere",
            "due": timezone.localdate(r.limite) if r.limite else None,
            "url": path_riapertura(r.voce.evento),
        }
        if not delega and r.limite and timezone.localdate(r.limite) <= oggi:
            riga["done_url"] = reverse("checklist_operativa:riaccensione", args=[r.pk])
            riga["done_label"] = "Riacceso"
        out.append(riga)
    return out
