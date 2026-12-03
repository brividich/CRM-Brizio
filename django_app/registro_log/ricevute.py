"""Ricevuta settimanale dei sigilli (Garante §4.5, inalterabilità e verificabilità).

Chi possiede la chiave dei sigilli e il server potrebbe rifare file e sigilli. Per questo ogni lunedì
l'elenco dei sigilli della settimana (giorno, flusso, righe, versione, sigillo) va per mail a persone che
**non** sono amministratori di sistema (direzione, DPO, RDD): una copia fuori dal server, con cui
confrontare i sigilli in sede di verifica. Gli indirizzi di amministratori vengono rifiutati sia quando
si salvano le impostazioni sia al momento dell'invio.

Schedule django-q ``registro_log_ricevuta`` (``automazioni/schedules.py``) → ``tasks.run_ricevuta``.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import date, timedelta

from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.utils import timezone

logger = logging.getLogger(__name__)

GIORNI_PRIMA_RICEVUTA = 7


def leggi_indirizzi(testo: str) -> list[str]:
    voci = re.split(r"[,;\s]+", testo or "")
    visti, out = set(), []
    for v in voci:
        v = v.strip().lower()
        if v and v not in visti:
            visti.add(v)
            out.append(v)
    return out


def indirizzi_non_validi(indirizzi) -> list[str]:
    errati = []
    for i in indirizzi:
        try:
            validate_email(i)
        except ValidationError:
            errati.append(i)
    return errati


def _ads():
    """(indirizzi, account) degli amministratori: AD privilegiati ed elenco degli AdS nominati.

    Contano anche le altre caselle e gli altri account della stessa persona (anagrafica): un AdS con un
    account amministrativo separato («adm-mrossi») e una casella personale (mario.rossi@…) resta un AdS.
    """
    from .models import AccountAD, AmministratoreSistema
    from .raccoglitore import privilegiati

    nomi = set(privilegiati())
    indirizzi = set()
    persone = set()
    for a in AccountAD.objects.only("sam", "email", "upn", "anagrafica_id"):
        if a.sam.lower() in nomi:
            indirizzi.update(x.lower() for x in (a.email, a.upn) if x)
            if a.anagrafica_id:
                persone.add(a.anagrafica_id)
    for ads in AmministratoreSistema.objects.all():
        if ads.attivo:
            indirizzi.update(x.lower() for x in ads.lista_account() if "@" in x)
            if ads.anagrafica_id:
                persone.add(ads.anagrafica_id)
    if persone:
        sam_persone = set()
        for a in AccountAD.objects.filter(anagrafica_id__in=persone).only("sam", "email", "upn"):
            indirizzi.update(x.lower() for x in (a.email, a.upn) if x)
            sam_persone.add(a.sam.lower())
        nomi |= sam_persone
        try:
            from django.db.models import Q

            from security.models import UtenteM365
        except ImportError:  # pragma: no cover - SOC non installato
            UtenteM365 = None
        if UtenteM365 is not None:
            filtro = Q(anagrafica_id__in=persone)
            if sam_persone:
                filtro |= Q(ad_sam__in=sam_persone)
            for u in UtenteM365.objects.filter(filtro).only("email", "upn", "alias_mail"):
                indirizzi.update(x.lower() for x in (u.email, u.upn, *(u.alias_mail or [])) if x and isinstance(x, str))
    return indirizzi, nomi


def indirizzi_di_amministratori(indirizzi) -> list[str]:
    """Gli indirizzi che appartengono a un amministratore di sistema (da rifiutare)."""
    ads_indirizzi, nomi = _ads()
    return [i for i in indirizzi if i.lower() in ads_indirizzi or i.split("@")[0].lower() in nomi]


def destinatari_validi(imp) -> tuple[list[str], list[str]]:
    """(destinatari a cui mandare, scartati perché amministratori o non validi)."""
    tutti = leggi_indirizzi(imp.ricevuta_destinatari)
    scartati = set(indirizzi_non_validi(tutti)) | set(indirizzi_di_amministratori(tutti))
    return [i for i in tutti if i not in scartati], sorted(scartati)


def sigilli_da_mandare(imp, oggi: date):
    from .models import SigilloGiorno

    # Ogni sigillo non ancora mandato, anche di un giorno già coperto: con i flussi i sigilli dello stesso
    # giorno possono nascere in momenti diversi (un file bloccato si sigilla al giro dopo).
    qs = SigilloGiorno.objects.filter(ricevuta_il__isnull=True, giorno__lt=oggi)
    if not imp.ricevuta_fino_al:
        qs = qs.filter(giorno__gte=oggi - timedelta(days=GIORNI_PRIMA_RICEVUTA))
    return list(qs.order_by("giorno", "flusso"))


def contenuto(sigilli) -> dict:
    righe = [{"giorno": s.giorno.isoformat(), "flusso": s.flusso, "righe": s.righe, "versione": s.versione,
              "hash_sigillo": s.hash_sigillo} for s in sigilli]
    testo = json.dumps(righe, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return {"sigilli": righe, "impronta": hashlib.sha256(testo.encode("utf-8")).hexdigest()}


def invia(oggi: date | None = None) -> dict:
    """Manda la ricevuta dei sigilli non ancora mandati. Senza destinatari validi non fa nulla."""
    from django.conf import settings
    from django.core.mail import EmailMultiAlternatives

    from core.audit import log_action
    from core.email_utils import email_facts_table, render_hub_email_html

    from .models import Impostazioni, SigilloGiorno

    oggi = oggi or timezone.localdate()
    imp = Impostazioni.corrente()
    a, scartati = destinatari_validi(imp)
    if scartati:
        logger.warning("Registro accessi: ricevuta, destinatari scartati (amministratori o non validi): %s", scartati)
    if not a:
        esito = {"inviata": False, "motivo": "nessun destinatario valido", "scartati": scartati}
        Impostazioni.objects.filter(pk=imp.pk).update(ricevuta_esito="Non inviata: nessun destinatario valido."[:500])
        return esito
    sigilli = sigilli_da_mandare(imp, oggi)
    if not sigilli:
        return {"inviata": False, "motivo": "nessun sigillo nuovo", "scartati": scartati}
    dati = contenuto(sigilli)
    dal, al = sigilli[0].giorno, sigilli[-1].giorno
    oggetto = f"Registro accessi: ricevuta dei sigilli dal {dal:%d/%m/%Y} al {al:%d/%m/%Y}"
    testo = ("Ricevuta settimanale dei sigilli dell'archivio del Registro accessi.\n"
             "Conservare questa mail: se in futuro un sigillo dell'archivio non coincide con quello qui sotto, "
             "l'archivio è stato rifatto dopo l'invio.\n\n"
             + "\n".join(f"{r['giorno']}  {r['flusso']}  {r['righe']} righe  {r['versione']}  {r['hash_sigillo']}"
                         for r in dati["sigilli"])
             + f"\n\nImpronta dell'elenco (SHA-256): {dati['impronta']}")
    tabella = email_facts_table([(f"{r['giorno']} · {r['flusso']} · {r['righe']} righe · {r['versione']}", r["hash_sigillo"])
                                 for r in dati["sigilli"]])
    html = render_hub_email_html(
        "<p>Conservare questa mail: se un sigillo dell'archivio non coincide con quello qui sotto, l'archivio è "
        "stato rifatto dopo l'invio.</p>" + tabella + f"<p>Impronta dell'elenco (SHA-256): {dati['impronta']}</p>",
        title="Ricevuta dei sigilli", email_type="Registro accessi")
    # Messaggio costruito qui e non con send_hub_mail: le regole dei flussi mail non devono poter
    # aggiungere destinatari (un amministratore riceverebbe la ricevuta che lo controlla).
    msg = EmailMultiAlternatives(oggetto, testo, getattr(settings, "DEFAULT_FROM_EMAIL", None) or None, a)
    msg.attach_alternative(html, "text/html")
    msg.attach(f"sigilli-{dal:%Y%m%d}-{al:%Y%m%d}.json", json.dumps(dati, ensure_ascii=False, indent=2), "application/json")
    try:
        msg.send()
    except Exception as exc:  # noqa: BLE001 - si riprova al giro dopo dagli stessi giorni
        Impostazioni.objects.filter(pk=imp.pk).update(ricevuta_esito=f"Invio non riuscito: {exc}"[:500])
        raise
    adesso = timezone.now()
    SigilloGiorno.objects.filter(pk__in=[x.pk for x in sigilli]).update(ricevuta_il=adesso)
    fino_al = max(al, imp.ricevuta_fino_al) if imp.ricevuta_fino_al else al
    Impostazioni.objects.filter(pk=imp.pk).update(
        ricevuta_fino_al=fino_al, ricevuta_inviata_il=adesso,
        ricevuta_esito=f"Inviata a {len(a)} destinatari: {len({x.giorno for x in sigilli})} giorni, {len(sigilli)} sigilli."[:500])
    log_action(None, "registro_log_ricevuta", "registro_log", {
        "dal": dal.isoformat(), "al": al.isoformat(), "giorni": len({x.giorno for x in sigilli}), "sigilli": len(sigilli),
        "destinatari": a,
        "impronta": dati["impronta"], "scartati": scartati})
    return {"inviata": True, "giorni": len({x.giorno for x in sigilli}), "sigilli": len(sigilli), "destinatari": a, "scartati": scartati, "impronta": dati["impronta"]}


def invia_prova(chi: str = "") -> dict:
    """«Manda una ricevuta di prova»: stessi destinatari e stesso mittente della ricevuta vera, nessun sigillo segnato.

    Serve a verificare subito indirizzi e posta senza aspettare il lunedì. Ritorna ``{"inviata", "a", "scartati", "motivo"}``.
    """
    from django.conf import settings
    from django.core.mail import EmailMultiAlternatives

    from core.email_utils import render_hub_email_html

    from .models import Impostazioni

    imp = Impostazioni.corrente()
    a, scartati = destinatari_validi(imp)
    if not a:
        return {"inviata": False, "a": [], "scartati": scartati,
                "motivo": "nessun destinatario valido (salvare prima gli indirizzi; gli amministratori sono esclusi)"}
    testo = ("Prova della ricevuta settimanale dei sigilli del Registro accessi"
             + (f", mandata da {chi}" if chi else "") + ".\n"
             "Se la leggete, il lunedì riceverete qui la ricevuta vera: conservatela.")
    html = render_hub_email_html("<p>" + testo.replace("\n", "<br>") + "</p>", title="Ricevuta dei sigilli: prova",
                                 email_type="Registro accessi")
    msg = EmailMultiAlternatives("Registro accessi: prova della ricevuta dei sigilli", testo,
                                 getattr(settings, "DEFAULT_FROM_EMAIL", None) or None, a)
    msg.attach_alternative(html, "text/html")
    try:
        msg.send()
    except Exception as exc:  # noqa: BLE001 - l'errore si mostra nella pagina
        return {"inviata": False, "a": a, "scartati": scartati, "motivo": f"invio non riuscito: {exc}"[:300]}
    return {"inviata": True, "a": a, "scartati": scartati, "motivo": ""}
