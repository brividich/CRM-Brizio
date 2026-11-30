"""Invito all'ospite pre-registrato (codice, QR, calendario) e avviso al referente."""
from __future__ import annotations

import io
from datetime import datetime

from django.utils import timezone

from automazioni.managed_flows import event_flow

ORGANIZZAZIONE = "Costruzioni Novicrom Srl"
# Mail agli esterni nel modello NOVICROM HUB, con il piè di pagina giusto per chi non è dipendente.
PIEDE_ESTERNI = {
    "footer_note": "Messaggio automatico di Costruzioni Novicrom Srl. Per informazioni risponda a questa mail "
                   "o contatti la persona che la aspetta.",
    "footer_line": "Costruzioni Novicrom Srl · NOVICROM HUB · Email automatica",
}


def _qr_png(codice: str) -> bytes:
    import qrcode

    buffer = io.BytesIO()
    qrcode.make(codice, box_size=8, border=2).save(buffer, format="PNG")
    return buffer.getvalue()


def _luogo(pre) -> str:
    sala = getattr(pre, "sala", None)
    return f"{ORGANIZZAZIONE} - {sala.nome}" if sala else ORGANIZZAZIONE


CID_QR = "qr-codice-accesso"


def _riquadro_qr(codice: str) -> str:
    """Il QR e il codice in un riquadro centrato, nei colori NOVICROM HUB (tabella: regge Outlook)."""
    from django.utils.html import escape

    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" align="center" '
        'style="margin:18px auto 6px;border-collapse:separate;border:1px solid #d8e1ec;border-radius:14px;background:#f8fafc;">'
        '<tr><td align="center" style="padding:18px 26px 16px;text-align:center;">'
        '<div style="font-size:11px;font-weight:700;letter-spacing:.09em;text-transform:uppercase;color:#64748b;">Codice di accesso</div>'
        f'<img src="cid:{CID_QR}" width="180" height="180" alt="QR del codice {escape(codice)}" '
        'style="display:block;width:180px;height:180px;margin:12px auto 10px;border:0;">'
        f'<div style="font-family:Consolas,Menlo,monospace;font-size:24px;font-weight:700;letter-spacing:.18em;color:#002b5c;">{escape(codice)}</div>'
        '<div style="font-size:12px;color:#64748b;margin-top:6px;">Lo mostri alla telecamera del chiosco o scriva il codice</div>'
        '</td></tr></table>'
    )


def _ics(pre, metodo: str) -> str | None:
    if not pre.data_visita:
        return None
    inizio = datetime.combine(pre.data_visita, pre.ora_inizio or datetime.min.time().replace(hour=9))
    fine = datetime.combine(pre.data_visita, pre.ora_fine or inizio.time().replace(hour=min(inizio.hour + 1, 23)))
    testo = lambda s: (s or "").replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")  # noqa: E731
    return "\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//NOVICROM HUB//Reception//IT", f"METHOD:{metodo}", "BEGIN:VEVENT",
        f"UID:prereg-{pre.codice}@novicrom-hub", f"DTSTAMP:{timezone.now():%Y%m%dT%H%M%SZ}",
        f"DTSTART;TZID=Europe/Rome:{inizio:%Y%m%dT%H%M%S}", f"DTEND;TZID=Europe/Rome:{fine:%Y%m%dT%H%M%S}",
        f"SUMMARY:{testo('Visita ' + ORGANIZZAZIONE if metodo == 'PUBLISH' else 'Visita di ' + pre.ospite_nome)}",
        f"DESCRIPTION:{testo('Codice di accesso: ' + pre.codice)}", f"LOCATION:{testo(_luogo(pre))}",
        "END:VEVENT", "END:VCALENDAR", "",
    ])


def valori_invito(pre) -> dict[str, str]:
    """Segnaposti della mail d'invito (personalizza.TESTI["invito_testo"])."""
    sala = pre.sala.nome if getattr(pre, "sala", None) else ""
    quando = ""
    if pre.data_visita:
        quando = f"Visita prevista: {pre.data_visita:%d/%m/%Y}"
        if pre.ora_inizio:
            quando += f" alle {pre.ora_inizio:%H:%M}"
        if sala:
            quando += f", {sala}" if sala.lower().startswith("sala") else f", sala {sala}"
    return {
        "nome": pre.ospite_nome, "referente": pre.referente_nome, "quando": quando, "sala": sala,
        "data": f"{pre.data_visita:%d/%m/%Y}" if pre.data_visita else "",
        "ora": f"{pre.ora_inizio:%H:%M}" if pre.ora_inizio else "", "codice": pre.codice,
        "scadenza": f"{timezone.localtime(pre.scade_il):%d/%m/%Y}", "azienda": pre.ospite_azienda or "",
    }


@event_flow("reception_invito")
def invia_invito(pre, *, solo_a: str = "", referente: bool = True, insieme=None) -> None:
    """``solo_a``: prova da Impostazioni, la mail all'ospite va a questo indirizzo e il referente non riceve niente.

    Invito multiplo: il referente riceve una mail sola (``referente`` solo sul primo) con tutti i nomi (``insieme``)."""
    from core.email_utils import send_hub_mail

    from . import personalizza

    from core.email_utils import text_to_html

    valori = valori_invito(pre)
    testo = personalizza.componi(personalizza.leggi("invito_testo"), valori)
    oggetto = personalizza.componi(personalizza.leggi("invito_oggetto"), valori)[:200]
    allegati = []
    invito = _ics(pre, "PUBLISH")
    if invito:
        allegati.append(("invito.ics", invito, "text/calendar"))
    # Il QR sta dentro la mail, sotto il testo (immagine inline «cid:»), non come allegato.
    send_hub_mail(oggetto, testo, [solo_a or pre.ospite_email], title="Invito in azienda",
                  email_type="Reception", badge="Visita", attachments=allegati,
                  body_html_fragment=text_to_html(testo) + _riquadro_qr(pre.codice),
                  inline_images=[(CID_QR, _qr_png(pre.codice), "image/png")], **PIEDE_ESTERNI)
    if solo_a or not referente:
        return
    avviso = _ics(pre, "REQUEST")
    if avviso and "@" in pre.referente_email:
        sala = f" Sala {pre.sala.nome}." if pre.sala_id else ""
        # Sala prenotata in Outlook: l'evento è già nel calendario del referente, niente secondo invito.
        gia_in_calendario = bool(pre.outlook_event_id)
        altri = [p for p in (insieme or []) if p.pk != pre.pk]
        chi = f"{pre.ospite_nome} e altri {len(altri)}" if altri else pre.ospite_nome
        elenco = "".join(f"\n- {p.ospite_nome}, codice {p.codice}" for p in [pre, *altri])
        send_hub_mail(f"Visita ospite: {chi}",
                      (f"{pre.ospite_nome} è atteso il {pre.data_visita:%d/%m/%Y}. Codice: {pre.codice}.{sala}"
                       if not altri else
                       f"Sono attesi il {pre.data_visita:%d/%m/%Y}:{elenco}\n{sala.strip()}")
                      + (" L'appuntamento con la sala è già nel tuo calendario." if gia_in_calendario else ""),
                      [pre.referente_email], title="Visita in programma", email_type="Reception",
                      attachments=[] if gia_in_calendario else [("visita.ics", avviso, "text/calendar")])


# --- Richieste di appuntamento dal modulo pubblico ---------------------------------------------


@event_flow("reception_conferma_richiesta")
def invia_conferma_richiesta(richiesta, link: str) -> None:
    """All'esterno: link per confermare l'email. Senza conferma la richiesta non arriva a nessuno."""
    from core.email_utils import send_hub_mail

    from . import personalizza
    from .servizi import ORE_CONFERMA_RICHIESTA

    valori = {"nome": richiesta.nome_completo, "data": f"{richiesta.data_visita:%d/%m/%Y}",
              "ore": str(ORE_CONFERMA_RICHIESTA), "link": link}
    send_hub_mail(personalizza.componi(personalizza.leggi("conferma_oggetto"), valori)[:200],
                  personalizza.componi(personalizza.leggi("conferma_testo"), valori), [richiesta.email],
                  title="Conferma la richiesta", email_type="Reception", badge="Visita", **PIEDE_ESTERNI)


def avvisa_nuova_richiesta(richiesta, link_referente: str, link_pannello: str) -> None:
    """Richiesta confermata: mail al referente riconosciuto, notifica nell'HUB a chi gestisce la reception."""
    from core.notifiche import invia_notifica
    from fornitori.tasks import _destinatari

    from .servizi import CHIAVE_RUOLI_RICHIESTE, RUOLI_RICHIESTE_PREDEFINITI

    quando = f"{richiesta.data_visita:%d/%m/%Y}" + (f" alle {richiesta.ora_inizio:%H:%M}" if richiesta.ora_inizio else "")
    riepilogo = (f"{richiesta.nome_completo}{f' ({richiesta.azienda})' if richiesta.azienda else ''} chiede di venire "
                 f"il {quando}. Motivo: {richiesta.motivo or 'non indicato'}.")
    if richiesta.referente and "@" in richiesta.referente.email:
        _mail_nuova_richiesta(richiesta, riepilogo, link_referente)
    testo = riepilogo + (f" Per {richiesta.referente.nome_elenco}." if richiesta.referente
                         else f" Persona indicata: «{richiesta.referente_indicato}», da assegnare.")
    for uid in _destinatari(CHIAVE_RUOLI_RICHIESTE, RUOLI_RICHIESTE_PREDEFINITI):
        invia_notifica(legacy_user_id=uid, tipo="reception_richiesta", messaggio=testo[:480], url_azione=link_pannello)


@event_flow("reception_nuova_richiesta")
def _mail_nuova_richiesta(richiesta, riepilogo: str, link_referente: str) -> None:
    """Mail al referente della richiesta confermata (la notifica nell'HUB parte comunque)."""
    from core.email_utils import send_hub_mail

    send_hub_mail(f"Richiesta di visita: {richiesta.nome_completo}",
                  f"{riepilogo}\n{('Messaggio: ' + richiesta.messaggio) if richiesta.messaggio else ''}\n\n"
                  f"Approva o rifiuta da qui: {link_referente}",
                  [richiesta.referente.email], title="Una richiesta di visita per te", email_type="Reception")


@event_flow("reception_rifiuto")
def invia_rifiuto(richiesta) -> None:
    from core.email_utils import send_hub_mail

    from . import personalizza

    valori = {"nome": richiesta.nome_completo, "data": f"{richiesta.data_visita:%d/%m/%Y}",
              "nota": f"Nota: {richiesta.nota_decisione}" if richiesta.nota_decisione else ""}
    send_hub_mail(personalizza.componi(personalizza.leggi("rifiuto_oggetto"), valori)[:200],
                  personalizza.componi(personalizza.leggi("rifiuto_testo"), valori), [richiesta.email],
                  title="Richiesta non accolta", email_type="Reception", badge="Visita", **PIEDE_ESTERNI)


def invia_scadenza(richiesta) -> None:
    """All'esterno: la sua richiesta è rimasta senza risposta e non vale più (prima di cancellarla)."""
    from core.email_utils import send_hub_mail

    if not (richiesta.email or "").strip():
        return
    send_hub_mail(
        f"Richiesta di visita del {richiesta.data_visita:%d/%m/%Y}: nessuna risposta",
        f"Gentile {richiesta.nome_completo},\n\nla sua richiesta di visita per il {richiesta.data_visita:%d/%m/%Y} "
        "non ha ricevuto risposta in tempo e non è più valida. Se desidera ancora venire, invii una nuova richiesta "
        "oppure contatti direttamente la persona che voleva incontrare.",
        [richiesta.email], title="Richiesta non più valida", email_type="Reception", badge="Visita", **PIEDE_ESTERNI)


def invia_annullamento(pre) -> None:
    """All'ospite: il suo invito è stato cancellato, il codice non vale più al chiosco."""
    from core.email_utils import send_hub_mail

    if not (pre.ospite_email or "").strip():
        return
    quando = f" del {pre.data_visita:%d/%m/%Y}" if pre.data_visita else ""
    send_hub_mail(
        f"Visita{quando} annullata",
        f"Gentile {pre.ospite_nome},\n\nla visita{quando} con {pre.referente_nome} è stata annullata e il codice "
        f"{pre.codice} non è più valido. Per un nuovo appuntamento contatti {pre.referente_nome}.",
        [pre.ospite_email], title="Visita annullata", email_type="Reception", badge="Visita", **PIEDE_ESTERNI)


def avvisa_referente_decisione(richiesta, *, approvata: bool, chi: str, link: str) -> None:
    """Al referente: la reception ha deciso al posto suo (campanella + mail)."""
    from core.email_utils import send_hub_mail
    from core.notifiche import invia_notifica_email

    referente = getattr(richiesta, "referente", None)
    email = (getattr(referente, "email", "") or "").strip()
    if not email:
        return
    esito = "approvata" if approvata else "rifiutata"
    testo = (f"{chi or 'La reception'} ha {esito.replace('ata', 'ato')} la richiesta di visita di {richiesta.nome_completo}"
             f" per il {richiesta.data_visita:%d/%m/%Y}.")
    if richiesta.nota_decisione:
        testo += f" Nota: {richiesta.nota_decisione}"
    invia_notifica_email(email, "reception_decisa", testo[:480], link)
    send_hub_mail(f"Richiesta di visita {esito}: {richiesta.nome_completo}", testo, [email],
                  title=f"Richiesta di visita {esito}", email_type="Reception")

