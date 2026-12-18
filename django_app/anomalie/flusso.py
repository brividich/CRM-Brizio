"""«Chi fa cosa» dopo una segnalazione: attesa della risposta, compiti, solleciti.

Giro completo di cliente e terzista:

1. «Segnalato» (capocommessa o qualità): l'anomalia resta aperta e aspetta la
   risposta, in carico a chi ha segnalato; chi segnala può indicare entro quando
   se l'aspetta;
2. «Registra risposta»: chi la registra sceglie l'esito e, nello stesso passo,
   chiude l'anomalia oppure affida il passo successivo a una persona con una
   scadenza (``AnomaliaCompito``): finché il compito è aperto tocca a lei;
3. fatto il compito, l'anomalia torna a chi l'ha affidato, che chiude o ne
   affida un altro.

Qui anche i solleciti del task orario (uno al giorno per voce): richieste di
informazioni scadute, compiti scaduti, risposte attese oltre la data.
Nessuna dipendenza dalle view. Mai bloccante dove avvisa.
"""
from __future__ import annotations

import logging
from datetime import date, datetime

from django.utils import timezone

from anomalie.avvisi import invia_notifica as _invia_notifica

logger = logging.getLogger(__name__)

# Senza una scadenza indicata, una richiesta di informazioni si sollecita dopo questi giorni.
GIORNI_SOLLECITO_RICHIESTA = 3
MAX_SOLLECITI = 5
NOTA_COMPITO_CHIUSO = "Chiuso con l'anomalia."
A_CHI = {"cliente": "del cliente", "terzista": "del terzista"}


def esiti() -> list[dict]:
    from .quality_models import AnomaliaCompito

    return [{"valore": v, "etichetta": e} for v, e in AnomaliaCompito.Esito.choices]


def etichetta_esito(valore: str) -> str:
    from .quality_models import AnomaliaCompito

    return dict(AnomaliaCompito.Esito.choices).get(valore, "")


def data_da_testo(valore) -> date | None:
    """``AAAA-MM-GG`` (campo data della pagina) → data; qualunque altra cosa → None."""
    testo = str(valore or "").strip()[:10]
    if not testo:
        return None
    try:
        return datetime.strptime(testo, "%Y-%m-%d").date()
    except ValueError:
        return None


# ── Dati per «a chi tocca» ─────────────────────────────────────────────────


def completa_info(ids: list[int], out: dict, vuota) -> None:
    """Aggiunge a ``info_per_anomalie`` compiti aperti / da verificare e risposte registrate."""
    from .quality_models import AnomaliaCompito, AnomaliaEsito

    for c in AnomaliaCompito.objects.filter(anomalia_id__in=ids, verificato_il__isnull=True).values(
            "anomalia_id", "assegnato_legacy_id", "creato_da_legacy_id", "fatto_il"):
        info = out.setdefault(c["anomalia_id"], vuota())
        if c["fatto_il"] is None:
            if c["assegnato_legacy_id"] not in info["compiti_aperti"]:
                info["compiti_aperti"].append(c["assegnato_legacy_id"])
        elif c["creato_da_legacy_id"] and c["creato_da_legacy_id"] not in info["compiti_da_verificare"]:
            info["compiti_da_verificare"].append(c["creato_da_legacy_id"])
    tipi = {AnomaliaEsito.Tipo.RISPOSTA_CLIENTE: "risposta_cliente",
            AnomaliaEsito.Tipo.RISPOSTA_TERZISTA: "risposta_terzista"}
    for aid, tipo in AnomaliaEsito.objects.filter(anomalia_id__in=ids, tipo__in=list(tipi)).values_list(
            "anomalia_id", "tipo").distinct():
        out.setdefault(aid, vuota())[tipi[tipo]] = True


def in_attesa_risposta(richiesti: dict, segnalati: dict, info: dict | None, *, appena_risposto=()) -> bool:
    """Si aspetta ancora una risposta: segnalato al cliente/terzista e risposta non registrata."""
    info = info or {}
    for chi in ("cliente", "terzista"):
        if (richiesti.get(chi) and segnalati.get(chi) and not info.get(f"risposta_{chi}")
                and chi not in appena_risposto):
            return True
    return False


def op_della_persona(legacy_id) -> set[str]:
    """Titoli OP (minuscoli) con anomalie aperte su cui la persona ha un compito aperto
    o un compito fatto da verificare: li deve poter aprire anche se non è dell'OP."""
    from .quality_models import AnomaliaCompito
    from .views import _fetch_all_dict

    if legacy_id is None:
        return set()
    me = int(legacy_id)
    ids = set(AnomaliaCompito.objects.filter(assegnato_legacy_id=me, fatto_il__isnull=True)
              .values_list("anomalia_id", flat=True))
    ids |= set(AnomaliaCompito.objects.filter(creato_da_legacy_id=me, fatto_il__isnull=False,
                                              verificato_il__isnull=True).values_list("anomalia_id", flat=True))
    out: set[str] = set()
    ids = sorted(ids)
    for i in range(0, len(ids), 500):
        blocco = ids[i:i + 500]
        for r in _fetch_all_dict(
                "SELECT ex_op_nominativo FROM anomalie WHERE COALESCE(chiudere, 0) = 0 AND id IN "
                f"({','.join(['%s'] * len(blocco))})", blocco):
            titolo = str(r.get("ex_op_nominativo") or "").strip().lower()
            if titolo:
                out.add(titolo)
    return out


# ── Payload per la pagina ──────────────────────────────────────────────────


def _g(d) -> str:
    return d.strftime("%d/%m/%Y") if d else ""


def _gh(dt) -> str:
    return timezone.localtime(dt).strftime("%d/%m/%Y %H:%M") if dt else ""


def compito_payload(c, oggi=None) -> dict:
    oggi = oggi or timezone.localdate()
    return {
        "id": c.pk, "origine": c.origine, "esito": c.esito, "esito_nome": etichetta_esito(c.esito),
        "cosa": c.cosa, "a_id": c.assegnato_legacy_id, "a": c.assegnato_nome,
        "scadenza": _g(c.scadenza), "in_ritardo": bool(c.fatto_il is None and c.scadenza and c.scadenza < oggi),
        "da": c.creato_da_display, "da_id": c.creato_da_legacy_id, "il": _gh(c.created_at),
        "aperto": c.fatto_il is None, "fatto_il": _gh(c.fatto_il), "fatto_da": c.fatto_da_display,
        "fatto_nota": c.fatto_nota, "da_verificare": bool(c.fatto_il and not c.verificato_il),
    }


def arricchisci_righe(righe: list[dict], *, chiave_id: str = "id") -> None:
    """Aggiunge a ogni riga ``compiti`` e ``attesa`` (date previste delle risposte)."""
    from .quality_models import AnomaliaCompito, AnomaliaSchedaQualita

    ids = []
    for r in righe:
        r["compiti"] = []
        r["attesa"] = {}
        try:
            ids.append(int(r.get(chiave_id)))
        except (TypeError, ValueError):
            continue
    if not ids:
        return
    try:
        oggi = timezone.localdate()
        compiti: dict[int, list] = {}
        for c in AnomaliaCompito.objects.filter(anomalia_id__in=ids):
            compiti.setdefault(c.anomalia_id, []).append(compito_payload(c, oggi))
        attese = {}
        for s in AnomaliaSchedaQualita.objects.filter(anomalia_id__in=ids).values(
                "anomalia_id", "risposta_cliente_entro", "risposta_terzista_entro"):
            voce = {}
            for chi in ("cliente", "terzista"):
                entro = s[f"risposta_{chi}_entro"]
                if entro:
                    voce[chi] = {"entro": _g(entro), "iso": entro.isoformat(), "in_ritardo": entro < oggi}
            attese[s["anomalia_id"]] = voce
    except Exception:
        logger.warning("anomalie: compiti e attese non letti", exc_info=True)
        return
    for r in righe:
        try:
            aid = int(r.get(chiave_id))
        except (TypeError, ValueError):
            continue
        r["compiti"] = compiti.get(aid, [])
        r["attesa"] = attese.get(aid, {})


# ── Scritture ──────────────────────────────────────────────────────────────


def imposta_attesa_entro(anomalia_id: int, chi: str, entro: date | None) -> bool:
    """Data prevista della risposta (None la toglie). True se è cambiata."""
    from .qualita_service import get_or_create_scheda
    from .quality_models import AnomaliaSchedaQualita

    if chi not in A_CHI:
        return False
    scheda, _ = get_or_create_scheda(int(anomalia_id))
    campo = f"risposta_{chi}_entro"
    if scheda is None or getattr(scheda, campo) == entro:
        return False
    AnomaliaSchedaQualita.objects.filter(pk=scheda.pk).update(**{campo: entro}, promemoria_risposta_il=None,
                                                              updated_at=timezone.now())
    return True


def crea_compito(*, anomalia_id: int, origine: str, esito: str, cosa: str, persona: dict, scadenza: date | None,
                 user=None, chi: str = "", chi_legacy_id=None, messaggio_id=None):
    """Affida il passo successivo. I compiti precedenti già fatti contano come verificati."""
    from .quality_models import AnomaliaCompito

    adesso = timezone.now()
    AnomaliaCompito.objects.filter(anomalia_id=int(anomalia_id), fatto_il__isnull=False,
                                   verificato_il__isnull=True).update(verificato_il=adesso)
    return AnomaliaCompito.objects.create(
        anomalia_id=int(anomalia_id), origine=origine, esito=esito, cosa=str(cosa or "").strip()[:4000],
        assegnato_legacy_id=int(persona["id"]), assegnato_nome=str(persona.get("nome") or "")[:200],
        scadenza=scadenza, messaggio_id=messaggio_id,
        creato_da=user if (user is not None and getattr(user, "is_authenticated", False)) else None,
        creato_da_display=(chi or "")[:200], creato_da_legacy_id=int(chi_legacy_id) if chi_legacy_id else None,
    )


def segna_fatto(compito, *, nota: str, chi: str) -> None:
    compito.fatto_il = timezone.now()
    compito.fatto_da_display = (chi or "")[:200]
    compito.fatto_nota = str(nota or "").strip()[:4000]
    # Senza qualcuno a cui tornare (autore non noto) il compito è già verificato.
    campi = ["fatto_il", "fatto_da_display", "fatto_nota"]
    if not compito.creato_da_legacy_id:
        compito.verificato_il = compito.fatto_il
        campi.append("verificato_il")
    compito.save(update_fields=campi)


def chiudi_compiti(anomalia_id: int, *, chi: str = "") -> int:
    """Anomalia chiusa: i compiti aperti si chiudono, quelli fatti contano come verificati."""
    from .quality_models import AnomaliaCompito

    adesso = timezone.now()
    AnomaliaCompito.objects.filter(anomalia_id=int(anomalia_id), fatto_il__isnull=False,
                                   verificato_il__isnull=True).update(verificato_il=adesso)
    return AnomaliaCompito.objects.filter(anomalia_id=int(anomalia_id), fatto_il__isnull=True).update(
        fatto_il=adesso, fatto_da_display=(chi or "")[:200], fatto_nota=NOTA_COMPITO_CHIUSO, verificato_il=adesso)


# ── Contesto dell'anomalia per le mail ─────────────────────────────────────


def contesto(anomalia_id: int, row: dict | None = None) -> dict:
    """P/N, S/N, descrizione e misure fuori tolleranza: quello che serve a capire
    la domanda senza aprire il portale. Solo dati dell'anomalia, mai bloccante."""
    out = {"part_number": "", "seriale": str((row or {}).get("seriale") or ""),
           "descrizione": str((row or {}).get("descrizione") or ""), "misure": [], "dove_pezzi": ""}
    try:
        from .quality_models import AnomaliaSchedaQualita

        s = AnomaliaSchedaQualita.objects.filter(anomalia_id=int(anomalia_id)).values(
            "part_number", "dettaglio_controllo", "dove_pezzi").first()
        if s:
            out["part_number"] = s["part_number"] or ""
            out["dove_pezzi"] = s["dove_pezzi"] or ""
            misure = (s["dettaglio_controllo"] or {}).get("misure") or []
            for m in misure[:6]:
                if not isinstance(m, dict):
                    continue
                nome = str(m.get("nome") or "").strip()
                rilevato = str(m.get("ril") or "").strip()
                nominale = str(m.get("nom") or "").strip()
                dove = str(m.get("dove") or "").strip()
                if nome or rilevato:
                    out["misure"].append(" · ".join(x for x in (
                        nome, f"nominale {nominale}" if nominale else "", f"rilevato {rilevato}" if rilevato else "",
                        dove,
                    ) if x)[:200])
    except Exception:
        logger.warning("flusso: contesto dell'anomalia non letto id=%s", anomalia_id, exc_info=True)
    return out


def righe_contesto(ctx: dict) -> list[list[str]]:
    """Righe «etichetta, valore» per la tabella delle mail."""
    righe = []
    if ctx.get("part_number"):
        righe.append(["P/N", ctx["part_number"]])
    righe.append(["S/N", ctx.get("seriale") or "—"])
    righe.append(["Anomalia", (ctx.get("descrizione") or "—")[:300]])
    for m in ctx.get("misure") or []:
        righe.append(["Misura", m])
    if ctx.get("dove_pezzi"):
        righe.append(["Dove sono i pezzi", ctx["dove_pezzi"][:200]])
    return righe


# ── Avvisi ─────────────────────────────────────────────────────────────────


def avvisa_compito(compito, *, op_id: str, row: dict | None = None, sollecito: bool = False) -> dict:
    """Notifica e mail a chi riceve il compito (o sollecito se è scaduto)."""
    from .automazioni_service import _render_mail, _send, contatto_operatore, op_portal_link, op_url
    from .codice import codice_anomalia

    esito = {"mail": False, "email": ""}
    codice = codice_anomalia(compito.anomalia_id) or "—"
    chi = compito.creato_da_display or "Un collega"
    entro = f" entro il {_g(compito.scadenza)}" if compito.scadenza else ""
    try:
        testo = (f"OP {op_id}, {codice}: compito in ritardo{entro} — {compito.cosa}" if sollecito
                 else f"OP {op_id}, {codice}: {chi} ti ha affidato un compito{entro} — {compito.cosa}")
        _invia_notifica(legacy_user_id=int(compito.assegnato_legacy_id), tipo="anomalia_da_gestire",
                        messaggio=testo[:500], url_azione=op_url(op_id))
    except Exception:
        logger.warning("compito: notifica non creata id=%s", compito.pk, exc_info=True)
    email, nome = contatto_operatore(compito.assegnato_legacy_id)
    esito["email"] = email
    if not email:
        return esito
    link = op_portal_link(op_id)
    ctx = contesto(compito.anomalia_id, row)
    # Un compito può nascere anche senza la risposta di cliente o terzista.
    origine = A_CHI.get(compito.origine, "")
    esito_txt = etichetta_esito(compito.esito) if origine else ""
    titolo = f"Compito in ritardo su {codice}" if sollecito else f"Hai un compito su {codice}"
    subject = (f"[Novicrom Hub] {'SOLLECITO · ' if sollecito else ''}OP {op_id} · {codice} — "
               f"da fare{entro}: {compito.cosa[:80]}")
    lines = [(f"Il compito che {chi} ti ha affidato sull'anomalia {codice} dell'OP {op_id} è in ritardo." if sollecito else
              f"{chi} ti ha affidato un compito sull'anomalia {codice} dell'OP {op_id}"
              f"{', dopo la risposta ' + origine if origine else ''}."), "",
             "Cosa fare:", f"  {compito.cosa}", f"  Scadenza: {_g(compito.scadenza) or 'non indicata'}"]
    if esito_txt:
        lines.append(f"  Esito della risposta {origine}: {esito_txt}")
    lines.append("")
    lines += [f"  {k}: {v}" for k, v in righe_contesto(ctx)]
    if link:
        lines += ["", f"Quando è fatto, segnalalo qui: {link}"]
    html = _render_mail(
        badge="Sollecito" if sollecito else "Compito affidato a te", eyebrow=f"OP {op_id} · {codice}", title=titolo,
        intro=f"{'Buongiorno ' + nome + ', ' if nome else ''}"
              + (f"il compito che {chi} ti ha affidato era da fare{entro}: «{compito.cosa[:600]}»." if sollecito
                 else f"{chi} ti chiede{entro}: «{compito.cosa[:600]}».")
              + (f" Esito della risposta {origine}: {esito_txt}." if esito_txt else ""),
        columns=["", "Dettaglio"], rows=righe_contesto(ctx),
        cta_url=link, cta_label="Apri e segna «Fatto»",
    )
    esito["mail"] = bool(_send(kind="compito_sollecito" if sollecito else "compito_affidato", subject=subject,
                               lines=lines, html=html, to=[email], op_id=op_id,
                               context={"anomalia_id": compito.anomalia_id, "compito": compito.pk}))
    return esito


def avvisa_compito_fatto(compito, *, op_id: str) -> None:
    """A chi ha affidato il compito: è stato fatto, l'anomalia torna a lui."""
    from .automazioni_service import _render_mail, _send, contatto_operatore, op_portal_link, op_url
    from .codice import codice_anomalia

    if not compito.creato_da_legacy_id:
        return
    codice = codice_anomalia(compito.anomalia_id) or "—"
    chi = compito.fatto_da_display or compito.assegnato_nome or "L'incaricato"
    try:
        _invia_notifica(legacy_user_id=int(compito.creato_da_legacy_id), tipo="anomalia_da_gestire",
                        messaggio=f"OP {op_id}, {codice}: {chi} ha fatto il compito «{compito.cosa[:200]}». "
                                  f"Tocca a te chiudere o affidare il passo successivo."[:500],
                        url_azione=op_url(op_id))
    except Exception:
        logger.warning("compito fatto: notifica non creata id=%s", compito.pk, exc_info=True)
    email, nome = contatto_operatore(compito.creato_da_legacy_id)
    if not email:
        return
    link = op_portal_link(op_id)
    lines = [f"{chi} ha fatto il compito che gli avevi affidato sull'anomalia {codice} dell'OP {op_id}.", "",
             "Compito:", f"  {compito.cosa}", "Cosa è stato fatto:", f"  {compito.fatto_nota or '—'}", "",
             "Ora tocca a te: chiudi l'anomalia o affida il passo successivo."]
    if link:
        lines += ["", f"Gestione anomalie: {link}"]
    html = _render_mail(
        badge="Compito fatto", eyebrow=f"OP {op_id} · {codice}", title="Il compito è stato fatto: tocca a te",
        intro=f"{'Buongiorno ' + nome + ', ' if nome else ''}{chi} ha fatto il compito. "
              "Chiudi l'anomalia o affida il passo successivo.",
        columns=["Compito", "Cosa è stato fatto"], rows=[[compito.cosa[:300], (compito.fatto_nota or "—")[:300]]],
        cta_url=link, cta_label="Apri in Gestione anomalie",
    )
    _send(kind="compito_fatto", subject=f"[Novicrom Hub] OP {op_id} · {codice} — compito fatto, tocca a te",
          lines=lines, html=html, to=[email], op_id=op_id,
          context={"anomalia_id": compito.anomalia_id, "compito": compito.pk})


# ── Solleciti del task orario ──────────────────────────────────────────────


def _righe_aperte(ids) -> dict[int, dict]:
    from .views import _fetch_all_dict

    out = {}
    ids = sorted({int(i) for i in ids})
    for i in range(0, len(ids), 500):
        blocco = ids[i:i + 500]
        for r in _fetch_all_dict(
                "SELECT id, ex_op_nominativo, seriale, descrizione FROM anomalie "
                f"WHERE COALESCE(chiudere, 0) = 0 AND id IN ({','.join(['%s'] * len(blocco))})", blocco):
            out[int(r["id"])] = r
    return out


def _gia_oggi(quando, oggi) -> bool:
    return bool(quando and timezone.localtime(quando).date() >= oggi)


def solleciti(now=None) -> dict:
    """Un sollecito al giorno per voce scaduta. Ritorna i conteggi."""
    from datetime import timedelta

    from .quality_models import AnomaliaCompito, AnomaliaRichiestaInfo, AnomaliaSchedaQualita

    now = now or timezone.now()
    oggi = timezone.localtime(now).date()
    out = {"richieste": 0, "compiti": 0, "risposte_attese": 0}

    # 1) Richieste di informazioni senza risposta oltre la scadenza (o da troppi giorni).
    try:
        soglia = now - timedelta(days=GIORNI_SOLLECITO_RICHIESTA)
        aperte = [r for r in AnomaliaRichiestaInfo.objects.filter(risposta_il__isnull=True, solleciti__lt=MAX_SOLLECITI)
                  if (r.scadenza < oggi if r.scadenza else r.created_at < soglia)
                  and not _gia_oggi(r.sollecito_il, oggi)]
        righe = _righe_aperte(r.anomalia_id for r in aperte)
        from .qualita_mail import invia_richiesta_info

        for r in aperte:
            row = righe.get(r.anomalia_id)
            if not row:
                continue
            try:
                invia_richiesta_info(richiesta=r, op_id=str(row.get("ex_op_nominativo") or "").strip(),
                                     seriale=str(row.get("seriale") or ""),
                                     descrizione=str(row.get("descrizione") or ""), sollecito=True)
                AnomaliaRichiestaInfo.objects.filter(pk=r.pk).update(sollecito_il=now, solleciti=(r.solleciti or 0) + 1)
                out["richieste"] += 1
            except Exception:
                logger.warning("solleciti: richiesta %s non sollecitata", r.pk, exc_info=True)
    except Exception:
        logger.warning("solleciti: richieste non lette", exc_info=True)

    # 2) Compiti scaduti.
    try:
        scaduti = [c for c in AnomaliaCompito.objects.filter(fatto_il__isnull=True, scadenza__lt=oggi)
                   if not _gia_oggi(c.sollecito_il, oggi)]
        righe = _righe_aperte(c.anomalia_id for c in scaduti)
        for c in scaduti:
            row = righe.get(c.anomalia_id)
            if not row:
                continue
            try:
                avvisa_compito(c, op_id=str(row.get("ex_op_nominativo") or "").strip(), row=row, sollecito=True)
                AnomaliaCompito.objects.filter(pk=c.pk).update(sollecito_il=now)
                out["compiti"] += 1
            except Exception:
                logger.warning("solleciti: compito %s non sollecitato", c.pk, exc_info=True)
    except Exception:
        logger.warning("solleciti: compiti non letti", exc_info=True)

    # 3) Risposta del cliente/terzista attesa oltre la data: promemoria a chi ha segnalato.
    try:
        from django.db.models import Q

        schede = [s for s in AnomaliaSchedaQualita.objects.filter(
            Q(risposta_cliente_entro__lt=oggi) | Q(risposta_terzista_entro__lt=oggi))
            if not _gia_oggi(s.promemoria_risposta_il, oggi)]
        righe = _righe_aperte(s.anomalia_id for s in schede)
        info = {}
        if righe:
            from .decisione_qualita import info_per_anomalie

            info = info_per_anomalie(list(righe))
        for s in schede:
            row = righe.get(s.anomalia_id)
            if not row:
                continue
            inviato = False
            for chi in ("cliente", "terzista"):
                entro = getattr(s, f"risposta_{chi}_entro")
                if (not entro or entro >= oggi or getattr(s, f"segnalato_{chi}_il") is None
                        or (info.get(s.anomalia_id) or {}).get(f"risposta_{chi}")):
                    continue
                if _promemoria_risposta(s, chi, row, entro):
                    inviato = True
            if inviato:
                AnomaliaSchedaQualita.objects.filter(pk=s.pk).update(promemoria_risposta_il=now)
                out["risposte_attese"] += 1
    except Exception:
        logger.warning("solleciti: risposte attese non lette", exc_info=True)
    return out


def _promemoria_risposta(scheda, chi: str, row: dict, entro) -> bool:
    """Promemoria a chi ha segnalato: la risposta era attesa entro una data passata."""
    from .automazioni_service import _render_mail, _send, contatto_operatore, op_portal_link, op_url
    from .codice import codice_anomalia
    from .mail_action_service import find_legacy_user_by_name

    nome_segnalatore = getattr(scheda, f"segnalato_{chi}_da") or ""
    utente = find_legacy_user_by_name(nome_segnalatore) if nome_segnalatore else None
    if utente is None:
        return False
    op_id = str(row.get("ex_op_nominativo") or "").strip()
    codice = codice_anomalia(scheda.anomalia_id) or "—"
    testo = (f"OP {op_id}, {codice}: la risposta {A_CHI[chi]} era attesa entro il {_g(entro)}. "
             "Sollecita, oppure registra la risposta o sposta la data.")
    try:
        _invia_notifica(legacy_user_id=int(utente.pk), tipo="anomalia_da_gestire", messaggio=testo[:500],
                        url_azione=op_url(op_id))
    except Exception:
        logger.warning("promemoria risposta: notifica non creata id=%s", scheda.anomalia_id, exc_info=True)
    email, nome = contatto_operatore(utente.pk)
    if not email:
        return True
    link = op_portal_link(op_id)
    ctx = contesto(scheda.anomalia_id, row)
    lines = [testo, ""] + [f"  {k}: {v}" for k, v in righe_contesto(ctx)]
    if link:
        lines += ["", f"Gestione anomalie: {link}"]
    html = _render_mail(
        badge="Risposta in ritardo", eyebrow=f"OP {op_id} · {codice}",
        title=f"La risposta {A_CHI[chi]} non è ancora arrivata",
        intro=f"{'Buongiorno ' + nome + ', ' if nome else ''}la risposta {A_CHI[chi]} era attesa entro il {_g(entro)}. "
              "Sollecita, oppure registra la risposta o sposta la data.",
        columns=["", "Dettaglio"], rows=righe_contesto(ctx), cta_url=link, cta_label="Apri in Gestione anomalie",
    )
    _send(kind="risposta_attesa", subject=f"[Novicrom Hub] OP {op_id} · {codice} — risposta {A_CHI[chi]} in ritardo",
          lines=lines, html=html, to=[email], op_id=op_id, context={"anomalia_id": scheda.anomalia_id, "chi": chi})
    return True
