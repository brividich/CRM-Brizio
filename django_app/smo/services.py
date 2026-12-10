"""Regole del flusso SMO: numerazione, passaggi di stato, avvisi, coda «Da gestire».

Le viste chiamano solo queste funzioni: così le regole (chi può cosa, in che stato) stanno in un posto.
Ogni passaggio scrive un ``SmoEvento`` e l'audit del portale.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Max, Q
from django.urls import reverse
from django.utils import timezone

from core.acl_v2 import request_has_permission_code

from .acl_bootstrap import PERM_IMPOSTAZIONI, PERM_VIEW
from .models import SchedaModifica as SMO, SmoEvento, SmoImpostazioni, nome_utente

logger = logging.getLogger(__name__)
S = SMO.Stato


class ErroreFlusso(Exception):
    """Passaggio non ammesso: il messaggio si mostra all'utente così com'è."""


# ── Permessi ────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Permessi:
    vede: bool
    redige: bool
    esegue: bool
    verifica: bool
    impostazioni: bool


def permessi(request) -> Permessi:
    memo = getattr(request, "_smo_permessi", None)
    if memo is not None:
        return memo
    # Redigere, eseguire e verificare li decide il ruolo dell'anagrafica (Impostazioni SMO → ruoli per casella).
    from . import firme

    caselle = firme.caselle_di(request.user)
    p = Permessi(
        vede=request_has_permission_code(request, PERM_VIEW),
        redige=firme.C.REDATTORE in caselle,
        esegue=firme.C.ESECUTORE in caselle,
        verifica=firme.C.CQU in caselle,
        impostazioni=request_has_permission_code(request, PERM_IMPOSTAZIONI),
    )
    try:
        request._smo_permessi = p
    except Exception:
        pass
    return p


def azioni_possibili(smo: SMO, user, p: Permessi) -> dict[str, bool]:
    """Quali pulsanti mostrare nella scheda. Le stesse regole valgono sul POST (``esegui_azione``)."""
    mia_bozza = smo.redattore_id == user.pk
    return {
        "modifica": (smo.stato == S.BOZZA and (p.redige or mia_bozza)) or (smo.stato == S.DA_ESEGUIRE and p.redige),
        "emetti": smo.stato == S.BOZZA and p.redige,
        "assegna": smo.stato == S.DA_ESEGUIRE and (p.redige or p.esegue),
        "prendi": smo.stato == S.DA_ESEGUIRE and p.esegue and smo.esecutore_id != user.pk,
        "esegui": smo.stato == S.DA_ESEGUIRE and p.esegue,
        "verifica": smo.stato == S.DA_VERIFICARE and p.verifica and smo.eseguita_da_id != user.pk,
        "verifica_bloccata_stessa_persona": smo.stato == S.DA_VERIFICARE and p.verifica and smo.eseguita_da_id == user.pk,
        "annulla": smo.stato in (S.BOZZA, S.DA_ESEGUIRE, S.DA_VERIFICARE) and (p.redige or (mia_bozza and smo.stato == S.BOZZA)),
        "allegati": smo.stato != S.ANNULLATA and (p.redige or p.esegue or p.verifica or mia_bozza),
    }


# ── Numerazione ─────────────────────────────────────────────────────────────

def _prossimo_numero(anno: int) -> int:
    from .trascrizione import PROGRESSIVO_BASE

    # Le SMO trascritte dal cartaceo (SMO-C-…) stanno sopra PROGRESSIVO_BASE: non contano.
    ultimo = (SMO.objects.filter(anno=anno, progressivo__lt=PROGRESSIVO_BASE)
              .aggregate(m=Max("progressivo"))["m"] or 0)
    return ultimo + 1


def crea(dati: dict, user, *, emetti: bool, request=None) -> SMO:
    """Crea la scheda col prossimo numero dell'anno (SMO-AAAA-NNNN). Riprova se due persone salvano insieme."""
    anno = timezone.localdate().year
    for _tentativo in range(5):
        prog = _prossimo_numero(anno)
        try:
            with transaction.atomic():
                smo = SMO(**dati, anno=anno, progressivo=prog, numero=f"SMO-{anno}-{prog:04d}", redattore=user)
                smo.save()
                evento(smo, SmoEvento.Tipo.CREATA, user, "Scheda creata.")
                break
        except IntegrityError:
            continue
    else:
        raise ErroreFlusso("Numero SMO non assegnato: riprova tra qualche secondo.")
    if emetti:
        emetti_smo(smo, user, request=request)
    return smo


# ── Eventi e avvisi ─────────────────────────────────────────────────────────

def evento(smo: SMO, tipo: str, user, testo: str = "") -> SmoEvento:
    reale = user if getattr(user, "pk", None) else None
    return SmoEvento.objects.create(smo=smo, tipo=tipo, utente=reale, utente_nome=nome_utente(reale)[:200],
                                    testo=testo[:4000])


def _audit(request, azione: str, smo: SMO, **extra) -> None:
    if request is None:
        return
    try:
        from core.audit import log_action

        log_action(request, azione, "smo", {"numero": smo.numero, "stato": smo.stato, **extra},
                   oggetto=smo, oggetto_tipo="SchedaModifica", oggetto_id=str(smo.pk))
    except Exception:
        logger.warning("SMO %s: audit non scritto (%s)", smo.pk, azione, exc_info=True)


def _legacy_id(user) -> int | None:
    try:
        return int(user.profile.legacy_user_id) if user.profile.legacy_user_id else None
    except Exception:
        return None


def _url(smo: SMO) -> str:
    return reverse("smo:dettaglio", args=[smo.pk])


def avvisa(utenti, tipo: str, smo: SMO, messaggio: str, *, escludi=None) -> None:
    """Notifica nel portale (e email, se accesa) a ogni utente, una volta sola, **dopo il commit**: se il passaggio
    di stato fallisce e torna indietro, nessuno riceve un avviso per una cosa che non è successa."""
    utenti = list(utenti)
    transaction.on_commit(lambda: _avvisa_ora(utenti, tipo, smo, messaggio, escludi=escludi))


def _avvisa_ora(utenti, tipo: str, smo: SMO, messaggio: str, *, escludi=None) -> int:
    from core.notifiche import invia_notifica

    imp = SmoImpostazioni.attuali()
    visti, inviati = set(), 0
    for u in utenti:
        if u is None or u.pk in visti or (escludi is not None and u.pk == escludi.pk) or not u.is_active:
            continue
        visti.add(u.pk)
        lid = _legacy_id(u)
        if lid:
            invia_notifica(lid, tipo, messaggio[:500], _url(smo))
            inviati += 1
        if imp.avvisi_email and u.email:
            _email(u, smo, messaggio)
    return inviati


def _email(user, smo: SMO, messaggio: str) -> None:
    try:
        from core.accounts.portal_links import portal_link
        from core.email_utils import email_cta, email_facts_table, send_hub_mail

        link = portal_link(_url(smo))
        righe = [("SMO", smo.numero), ("P/N", f"{smo.pn}{' ESP ' + smo.esponente if smo.esponente else ''}"),
                 ("Tipologia", ", ".join(smo.tipologie) or "—"), ("Priorità", smo.get_priorita_display()),
                 ("Scadenza", smo.scadenza.strftime("%d/%m/%Y") if smo.scadenza else "—")]
        html = f"<p>{messaggio}</p>{email_facts_table(righe)}" + (email_cta("Apri la SMO", link) if link else "")
        send_hub_mail(
            subject=f"[Novicrom Hub] {smo.numero} · P/N {smo.pn} — {messaggio[:80]}",
            body_text=f"{messaggio}\n\n{smo.numero} · P/N {smo.pn}\n{link}",
            recipients=[user.email], title=messaggio, email_type="SMO", badge=smo.numero,
            body_html_fragment=html, fail_silently=True,
        )
    except Exception:
        logger.warning("SMO %s: email a %s non inviata", smo.pk, user.pk, exc_info=True)


def esecutori_possibili() -> list:
    """Chi può essere scelto come esecutore: chi ricopre i ruoli della casella Esecutore (Impostazioni SMO)."""
    from . import firme

    return firme.utenti(firme.C.ESECUTORE)


def verificatori() -> list:
    from . import firme

    return firme.utenti(firme.C.CQU)


# ── Passaggi di stato ───────────────────────────────────────────────────────

def scadenza_proposta(priorita: str):
    imp = SmoImpostazioni.attuali()
    giorni = imp.giorni_scadenza_urgente if priorita == SMO.Priorita.URGENTE else imp.giorni_scadenza
    return timezone.localdate() + timedelta(days=giorni)


def emetti_smo(smo: SMO, user, *, request=None) -> None:
    if smo.stato != S.BOZZA:
        raise ErroreFlusso("Si emette solo una bozza.")
    smo.stato = S.DA_ESEGUIRE
    smo.emessa_il = timezone.now()
    smo.redattore_nome = nome_utente(user)[:200]
    if not smo.scadenza:
        smo.scadenza = scadenza_proposta(smo.priorita)
    smo.save()
    evento(smo, SmoEvento.Tipo.EMESSA, user, f"Firma del redattore. Scadenza {smo.scadenza:%d/%m/%Y}.")
    _audit(request, "smo_emessa", smo)
    _attrezzatura(smo, "emessa", user)
    destinatari = [smo.esecutore] if smo.esecutore_id else esecutori_possibili()
    avvisa(destinatari, "smo_da_eseguire", smo,
           f"{smo.numero} da eseguire{' (URGENTE)' if smo.urgente else ''}: P/N {smo.pn} · {', '.join(smo.tipologie)}",
           escludi=user)


def assegna(smo: SMO, user, esecutore, *, request=None) -> None:
    if smo.stato != S.DA_ESEGUIRE:
        raise ErroreFlusso("Si assegna solo una SMO da eseguire.")
    if esecutore is not None and esecutore.pk not in {u.pk for u in esecutori_possibili()}:
        raise ErroreFlusso("Questa persona non ricopre un ruolo della casella Esecutore (Impostazioni SMO).")
    smo.esecutore = esecutore
    smo.presa_il = None
    smo.save()
    evento(smo, SmoEvento.Tipo.ASSEGNATA, user, f"Assegnata a {nome_utente(esecutore)}." if esecutore else "Esecutore tolto.")
    _audit(request, "smo_assegnata", smo, esecutore=nome_utente(esecutore))
    if esecutore is not None:
        avvisa([esecutore], "smo_da_eseguire", smo, f"{smo.numero} assegnata a te: P/N {smo.pn} · {', '.join(smo.tipologie)}",
               escludi=user)


def prendi(smo: SMO, user, *, request=None) -> None:
    if smo.stato != S.DA_ESEGUIRE:
        raise ErroreFlusso("Si prende in carico solo una SMO da eseguire.")
    smo.esecutore = user
    smo.presa_il = timezone.now()
    smo.save()
    evento(smo, SmoEvento.Tipo.PRESA, user, "Presa in carico.")
    _audit(request, "smo_presa", smo)


def esegui(smo: SMO, user, *, esito: str, revisione_dopo: str = "", request=None, revisioni=None) -> None:
    """``revisione_dopo`` = nuova revisione del primo programma; ``revisioni`` = {pk SmoProgramma: revisione} degli
    altri programmi della SMO (n.50): con la modifica al programma ogni programma vuole la sua."""
    from .programmi import altri as altri_programmi

    if smo.stato != S.DA_ESEGUIRE:
        raise ErroreFlusso("Si esegue solo una SMO da eseguire.")
    esito = (esito or "").strip()
    if not esito:
        raise ErroreFlusso("Scrivi cosa è stato fatto.")
    revisione_dopo = (revisione_dopo or "").strip()
    if smo.mod_programma and not revisione_dopo:
        raise ErroreFlusso("Modifica al programma: indica la nuova revisione (MTSI CN 08 §5.7).")
    altri = altri_programmi(smo) if smo.mod_programma else []
    revisioni = {int(k): (v or "").strip()[:20] for k, v in (revisioni or {}).items()}
    mancano = [p.programma for p in altri if not revisioni.get(p.pk)]
    if mancano:
        raise ErroreFlusso(f"Modifica al programma: indica la nuova revisione anche di {', '.join(mancano)}.")
    for p in altri:
        p.revisione_dopo = revisioni[p.pk]
        p.save(update_fields=["revisione_dopo"])
    smo.esito_esecuzione = esito
    smo.revisione_dopo = revisione_dopo[:20]
    smo.eseguita_da = user
    smo.eseguita_da_nome = nome_utente(user)[:200]
    smo.eseguita_il = timezone.now()
    if not smo.esecutore_id:
        smo.esecutore = user
    smo.stato = S.DA_VERIFICARE
    smo.save()
    evento(smo, SmoEvento.Tipo.ESEGUITA, user, f"Firma dell'esecutore. {esito}")
    _audit(request, "smo_eseguita", smo)
    _attrezzatura(smo, "eseguita", user)
    avvisa(verificatori() + [smo.redattore], "smo_da_verificare", smo,
           f"{smo.numero} eseguita, da verificare: P/N {smo.pn}", escludi=user)


def verifica(smo: SMO, user, *, conforme: bool, note: str = "", request=None) -> None:
    if smo.stato != S.DA_VERIFICARE:
        raise ErroreFlusso("Si verifica solo una SMO eseguita.")
    if smo.eseguita_da_id == user.pk:
        raise ErroreFlusso("Chi ha eseguito la modifica non può verificarla: serve un'altra persona del controllo qualità.")
    note = (note or "").strip()
    if not conforme and not note:
        raise ErroreFlusso("Per respingere scrivi cosa non va.")
    smo.note_verifica = note
    if conforme:
        smo.esito_verifica = SMO.Esito.CONFORME
        smo.verificata_da = user
        smo.verificata_da_nome = nome_utente(user)[:200]
        smo.verificata_il = timezone.now()
        smo.stato = S.CHIUSA
        smo.save()
        evento(smo, SmoEvento.Tipo.VERIFICATA, user, f"Firma del CQU: conforme.{' ' + note if note else ''}")
        _audit(request, "smo_chiusa", smo)
        _attrezzatura(smo, "chiusa", user)
        avvisa([smo.redattore, smo.eseguita_da], "smo_chiusa", smo, f"{smo.numero} verificata e chiusa: P/N {smo.pn}",
               escludi=user)
        transaction.on_commit(lambda: _anomalie_alla_chiusura(smo.pk))
    else:
        smo.esito_verifica = SMO.Esito.NON_CONFORME
        smo.n_respinte += 1
        smo.stato = S.DA_ESEGUIRE
        smo.eseguita_il = None
        smo.save()
        evento(smo, SmoEvento.Tipo.RESPINTA, user, note)
        _audit(request, "smo_respinta", smo, note=note[:200])
        _attrezzatura(smo, "respinta", user)
        avvisa([smo.esecutore or smo.eseguita_da, smo.redattore], "smo_respinta", smo,
               f"{smo.numero} respinta dal controllo: {note[:120]}", escludi=user)


def annulla(smo: SMO, user, *, motivo: str, request=None) -> None:
    if smo.stato not in SMO.STATI_APERTI:
        raise ErroreFlusso("Questa SMO non si può più annullare.")
    motivo = (motivo or "").strip()
    if not motivo:
        raise ErroreFlusso("Scrivi perché la annulli.")
    era_emessa = smo.stato != S.BOZZA
    smo.stato = S.ANNULLATA
    smo.annullata_motivo = motivo
    smo.save()
    evento(smo, SmoEvento.Tipo.ANNULLATA, user, motivo)
    _audit(request, "smo_annullata", smo, motivo=motivo[:200])
    if era_emessa:
        _attrezzatura(smo, "annullata", user)


def _anomalie_alla_chiusura(smo_id: int) -> None:
    """Gestione anomalie: azione effettuata nelle anomalie collegate e avviso al capocommessa. Mai bloccante."""
    try:
        from .anomalie_link import alla_chiusura

        alla_chiusura(smo_id)
    except Exception:
        logger.warning("SMO %s: anomalie collegate non aggiornate alla chiusura", smo_id, exc_info=True)


def _attrezzatura(smo: SMO, passaggio: str, user, **kw) -> None:
    """Gestione Attrezzatura: stato «Da modificare», storico e note (``smo/attrezzatura.py``)."""
    from . import attrezzatura

    attrezzatura.al_passaggio(smo, passaggio, user, **kw)


def segna_azione_nc_fatta(smo: SMO, request) -> bool:
    """Dopo la chiusura: segna «Fatta» l'azione correttiva collegata, se chi chiude può modificare la NC."""
    azione = smo.nc_azione
    if azione is None or azione.stato in ("FATTA", "ANNULLATA"):
        return False
    try:
        from anomalie import nc_views

        if not nc_views._permessi(request, azione.nc)["modifica"]:
            return False
    except Exception:
        return False
    azione.stato = "FATTA"
    azione.completata_il = timezone.localdate()
    azione.esito = (azione.esito + " · " if azione.esito else "") + f"{smo.numero} verificata conforme"
    azione.save(update_fields=["stato", "completata_il", "esito"])
    evento(smo, SmoEvento.Tipo.MODIFICATA, request.user, f"Azione correttiva della NC {azione.nc.protocollo} segnata come fatta.")
    return True


# ── Coda «Da gestire» ───────────────────────────────────────────────────────

def _ordina(qs):
    # Prima le urgenti, poi per scadenza (le senza scadenza in fondo), poi le più vecchie.
    from django.db.models import Case, IntegerField, Value, When

    return qs.annotate(_u=Case(When(priorita=SMO.Priorita.URGENTE, then=Value(0)), default=Value(1),
                               output_field=IntegerField()),
                       _s=Case(When(scadenza__isnull=True, then=Value(1)), default=Value(0), output_field=IntegerField())
                       ).order_by("_u", "_s", "scadenza", "anno", "progressivo")


def coda(request) -> list[dict]:
    """Le sezioni della pagina «Da gestire» per l'utente, solo quelle che gli competono."""
    p = permessi(request)
    u = request.user
    base = SMO.objects.select_related("redattore", "esecutore", "eseguita_da")
    sezioni = []
    # Assegnate a te: compaiono anche senza il permesso (es. permesso tolto dopo l'assegnazione), così nessuna
    # SMO resta senza qualcuno che la veda; l'esecuzione resta comunque soggetta al permesso.
    mie = list(_ordina(base.filter(stato=S.DA_ESEGUIRE, esecutore=u)))
    if p.esegue or mie:
        sezioni.append({
            "chiave": "mie", "titolo": "Da eseguire — assegnate a te",
            "vuoto": "Nessuna SMO assegnata a te.",
            "righe": mie,
            "azione": "esegui" if p.esegue else "",
        })
    if p.esegue:
        sezioni.append({
            "chiave": "libere", "titolo": "Da eseguire — senza esecutore",
            "vuoto": "Nessuna SMO in attesa di qualcuno che la prenda.",
            "righe": list(_ordina(base.filter(stato=S.DA_ESEGUIRE, esecutore__isnull=True))),
            "azione": "prendi",
        })
    if p.verifica:
        sezioni.append({
            "chiave": "verifica", "titolo": "Da verificare (CQU)",
            "vuoto": "Nessuna SMO da verificare.",
            "righe": list(_ordina(base.filter(stato=S.DA_VERIFICARE).exclude(eseguita_da=u))),
            "azione": "verifica",
        })
    if p.redige or base.filter(redattore=u).exists():
        sezioni.append({
            "chiave": "bozze", "titolo": "Le tue bozze",
            "vuoto": "Nessuna bozza.",
            "righe": list(base.filter(stato=S.BOZZA, redattore=u).order_by("-creata_il")),
            "azione": "emetti",
        })
        sezioni.append({
            "chiave": "emesse", "titolo": "Emesse da te, in corso",
            "vuoto": "Nessuna SMO emessa da te in corso.",
            "righe": list(_ordina(base.filter(stato__in=(S.DA_ESEGUIRE, S.DA_VERIFICARE), redattore=u))),
            "azione": "",
        })
    try:
        from .anomalie_link import segna

        segna([s for sez in sezioni for s in sez["righe"]])
    except Exception:
        logger.warning("SMO: anomalie di origine non lette per «Da gestire»", exc_info=True)
    return sezioni


def conteggio_da_gestire(request) -> int:
    """Quante SMO aspettano un'azione dell'utente (per il riquadro e il menu)."""
    p = permessi(request)
    u = request.user
    q = Q(pk__in=[])
    q |= Q(stato=S.DA_ESEGUIRE, esecutore=u)
    if p.esegue:
        q |= Q(stato=S.DA_ESEGUIRE, esecutore__isnull=True)
    if p.verifica:
        q |= Q(stato=S.DA_VERIFICARE) & ~Q(eseguita_da=u)
    q |= Q(stato=S.BOZZA, redattore=u)
    return SMO.objects.filter(q).count()


def utenti_attivi():
    return get_user_model().objects.filter(is_active=True).order_by("last_name", "first_name", "username")


# ── «Le mie attività» (pagina e Home) ───────────────────────────────────────

_RUOLO_SEZIONE = {"mie": "da eseguire, assegnata a te", "libere": "da eseguire, senza esecutore",
                  "verifica": "da verificare (CQU)", "bozze": "bozza da completare ed emettere"}


def sezione_mie_attivita(request, limite: int = 30) -> dict | None:
    """Sezione «SMO da gestire» di «Le mie attività»: le stesse voci della pagina «Da gestire» del modulo
    (senza «Emesse da te, in corso», che non sono cose da fare per chi le ha emesse). ``None`` a chi non ha
    nessun ruolo SMO e nessuna bozza: la sezione non compare. Le voci in più sezioni (es. libera e tua bozza)
    compaiono una volta."""
    p = permessi(request)
    sezioni = [x for x in coda(request) if x["chiave"] in _RUOLO_SEZIONE]
    if not (p.esegue or p.verifica or p.redige) and not any(x["righe"] for x in sezioni):
        return None
    oggi = timezone.localdate()
    viste, voci = set(), []
    for sez in sezioni:
        for smo in sez["righe"]:
            if smo.pk in viste:
                continue
            viste.add(smo.pk)
            voci.append({
                "code": smo.numero,
                "title": f"P/N {smo.pn} · {', '.join(smo.tipologie)} · {smo.descrizione[:90]}",
                "meta": " · ".join(x for x in [
                    _RUOLO_SEZIONE[sez["chiave"]],
                    "respinta dal CQU" if smo.n_respinte and smo.stato == S.DA_ESEGUIRE else "",
                    f"redattore {smo.nome_redattore}" if smo.nome_redattore else "",
                    f"da {smo.da_anomalie['testo']}" if getattr(smo, "da_anomalie", None) else "",
                ] if x),
                "status": smo.get_stato_display(),
                "priority": "URGENTE" if smo.urgente else "",
                "due": smo.scadenza if smo.stato != S.BOZZA else None,
                "url": reverse("smo:dettaglio", args=[smo.pk]),
            })
    urgenti = sum(1 for v in voci if v["priority"])
    scadute = sum(1 for v in voci if v["due"] and v["due"] < oggi)
    nota = " · ".join(x for x in [f"{urgenti} urgent{'e' if urgenti == 1 else 'i'}" if urgenti else "",
                                  f"{scadute} scadut{'a' if scadute == 1 else 'e'}" if scadute else ""] if x)
    return {"items": voci[:limite], "total": len(voci), "nota": nota}

