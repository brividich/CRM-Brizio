"""Numeri e controlli delle pagine Panoramica e Conformità del Registro accessi: un solo posto per ognuno.

- :func:`semaforo`: «Il registro è a norma?», 8 controlli calcolati, ognuno col link alla prova;
- :func:`riquadri`: i 6 riquadri della Panoramica, contati con gli stessi filtri della pagina Consulta che aprono;
- :func:`da_guardare`: un fatto per riga (eventi uguali raggruppati), con il link all'elenco esatto;
- :func:`requisiti`: la tabella R1-R17 di PROGETTO.md con lo stato calcolato;
- :func:`trattamento` e :func:`backup`: la scheda per il registro dei trattamenti (R16) e backup/ripristino (R17);
- :func:`fonti_salute`: una riga per fonte attiva con «risponde sì/no» (controllo n. 2 e Impostazioni › Fonti dei dati).
"""
from __future__ import annotations

from datetime import timedelta
from urllib.parse import urlencode

from django.db.models import Count, Max, Q
from django.urls import reverse
from django.utils import timezone

from . import archivio, consulta, flussi, regole

OK, ATTENZIONE, KO, INFO = "ok", "attenzione", "ko", "info"
GIORNI_RICEVUTA = 8  # la ricevuta parte ogni lunedì: oltre 8 giorni ne è saltata una
GIORNI_BACKUP = 8
GIORNI_GIORNALIERO = 2  # oltre, il controllo giornaliero dell'archivio è fermo e «nessuno alterato» non vale più
MESI_PROVA_RIPRISTINO = 12
MINUTI_INTERRUZIONE = 30  # sotto, un'interruzione non va giustificata (come nella verifica annuale)


def _url(nome: str, frammento: str = "", **parametri) -> str:
    url = reverse(f"security:{nome}")
    if parametri:
        url += "?" + urlencode(parametri)
    return url + (f"#{frammento}" if frammento else "")


def url_consulta(parametri: dict) -> str:
    return _url("registro_log_eventi", **parametri)


# ── Fatti di base (letti una volta, usati da semaforo e requisiti) ───────────


def fonte_risponde(f, ora=None) -> bool:
    """Una fonte risponde se l'ultima lettura è riuscita; un syslog (che non si legge) se ha mandato righe nelle 24 ore."""
    from .models import FonteLog

    ora = ora or timezone.now()
    if f.tipo == FonteLog.TIPO_SYSLOG:
        return bool(f.ultimo_evento_il and f.ultimo_evento_il >= ora - timedelta(hours=24))
    return f.stato == FonteLog.STATO_OK


def fonti_salute(ora=None) -> list[dict]:
    """Le fonti attive del registro, una riga ciascuna: risponde, ultima lettura, ultimo evento, errore."""
    from .models import FonteLog

    ora = ora or timezone.now()
    righe = []
    for f in FonteLog.objects.filter(attiva=True).order_by("nome"):
        risponde = fonte_risponde(f, ora)
        if risponde:
            frase = "Risponde."
        elif f.tipo == FonteLog.TIPO_SYSLOG:
            frase = "Nessuna riga nelle ultime 24 ore."
        elif f.stato == FonteLog.STATO_MAI:
            frase = "Mai letta."
        else:
            frase = f.ultimo_errore[:300] or "L'ultima lettura non è riuscita."
        righe.append({"fonte": f, "nome": f.nome, "tipo": f.get_tipo_display(), "risponde": risponde, "frase": frase,
                      "ultima_lettura": f.ultima_lettura_il, "ultimo_evento": f.ultimo_evento_il})
    return righe


def fatti(imp=None) -> dict:
    from .ciclo import battito, giorni_senza_giornaliero
    from .models import AmministratoreSistema, FonteLog, Impostazioni, Interruzione, SigilloGiorno, VerificaAnnuale
    from .raccoglitore import privilegiati_senza_nomina

    imp = imp or Impostazioni.corrente()
    ora = timezone.now()
    oggi = timezone.localdate()
    b = battito()
    attive = FonteLog.objects.filter(attiva=True)
    salute = fonti_salute(ora)
    fonti_ok = sum(1 for r in salute if r["risponde"])
    vivi = SigilloGiorno.objects.filter(eliminato_il__isnull=True)
    insiemi = archivio.insiemi_sigilli()
    ads = [a for a in AmministratoreSistema.objects.all() if a.attivo]
    try:
        senza_nomina = sorted(privilegiati_senza_nomina())
    except Exception:  # noqa: BLE001 - AD non letto: lo dice il controllo
        senza_nomina = []
    primo = SigilloGiorno.objects.order_by("giorno").values_list("giorno", flat=True).first()
    anno_verifica = oggi.year - 1
    da_giustificare = Interruzione.objects.filter(dal__gte=ora - timedelta(days=365), giustificazione="").exclude(
        al__isnull=True).filter(al__gte=ora - timedelta(days=365))
    da_giustificare = [i for i in da_giustificare if (i.al - i.dal) >= timedelta(minutes=MINUTI_INTERRUZIONE)]
    return {
        "imp": imp, "battito": b, "oggi": oggi, "ora": ora,
        "fonti": attive.count(), "fonti_ok": fonti_ok,
        "fonti_mute": [r["nome"] for r in salute if not r["risponde"]],
        "giornaliero_fermo": giorni_senza_giornaliero(oggi) if imp.attivo else None,
        "interruzioni_aperte": list(Interruzione.objects.filter(al__isnull=True).order_by("-dal")),
        "da_giustificare": len(da_giustificare),
        "giorni_sigillati": vivi.values("giorno").distinct().count(),
        "ultimo_sigillo": vivi.order_by("-giorno").values_list("giorno", flat=True).first(),
        "non_integri": insiemi["non_integri"].values("giorno").distinct().count(),
        "da_copiare_vecchi": insiemi["da_copiare"].filter(giorno__lt=oggi - timedelta(days=1)).count(),
        "copia_configurata": bool((imp.copia_cartella or "").strip() or imp.copia_sharepoint),
        "con_chiave": bool(archivio.chiave_sigillo()),
        "flussi_attivi": vivi.exclude(flusso=flussi.TUTTO).exists(),
        "ads": ads,
        "ads_senza_documento": [a.nome for a in ads if not a.documento_nomina],
        "ads_revisione_scaduta": [a.nome for a in ads if a.prossima_revisione and a.prossima_revisione < oggi],
        "senza_nomina": senza_nomina,
        "anno_verifica": anno_verifica,
        "verifica_dovuta": bool(primo and primo.year <= anno_verifica),
        "verifica": VerificaAnnuale.objects.filter(anno=anno_verifica).first(),
    }


# ── Semaforo: «Il registro è a norma?» ──────────────────────────────────────


def _controllo(codice, titolo, ok, nota, prova, titolo_prova="Prova"):
    return {"codice": codice, "titolo": titolo, "ok": ok, "nota": nota, "prova": prova, "titolo_prova": titolo_prova}


def _ricevuta(imp, oggi) -> tuple[bool | None, str]:
    from . import ricevute

    validi, scartati = ricevute.destinatari_validi(imp)
    if not validi:
        return False, ("Nessun destinatario valido" + (f" ({len(scartati)} scartati: amministratori o non validi)"
                                                       if scartati else "") + ".")
    if not imp.ricevuta_inviata_il:
        return None, "Destinatari impostati, prima ricevuta il prossimo lunedì."
    giorni = (oggi - timezone.localtime(imp.ricevuta_inviata_il).date()).days
    if giorni > GIORNI_RICEVUTA or (imp.ricevuta_esito or "").startswith(("Invio non riuscito", "Non inviata")):
        return False, f"Ultima il {timezone.localtime(imp.ricevuta_inviata_il):%d/%m/%Y}. {imp.ricevuta_esito}".strip()
    return True, f"Ultima il {timezone.localtime(imp.ricevuta_inviata_il):%d/%m/%Y} a {len(validi)} destinatari."


def semaforo(f: dict | None = None) -> dict:
    f = f or fatti()
    imp, b, oggi = f["imp"], f["battito"], f["oggi"]
    controlli = []
    # 1. raccolta
    if not imp.attivo:
        ok, nota = False, "Raccolta spenta."
    elif not b["vivo"]:
        ok, nota = False, (f"Raccoglitore fermo dal {timezone.localtime(b['at']):%d/%m/%Y %H:%M}." if b["at"]
                           else "Raccoglitore mai partito.")
    elif f["interruzioni_aperte"]:
        ok, nota = False, f"{len(f['interruzioni_aperte'])} interruzion{'e' if len(f['interruzioni_aperte']) == 1 else 'i'} in corso."
    else:
        ok, nota = True, f"Ultimo segnale alle {timezone.localtime(b['at']):%H:%M}, nessuna interruzione in corso."
    controlli.append(_controllo("raccolta", "Raccolta attiva e continua", ok, nota, _url("registro_log_archivio", "interruzioni")))
    # 2. fonti
    if not f["fonti"]:
        ok, nota = False, "Nessuna fonte collegata."
    else:
        ok, nota = f["fonti_ok"] >= f["fonti"], f"{f['fonti_ok']} fonti su {f['fonti']} rispondono."
        if f.get("fonti_mute"):
            nota += f" Ferme: {', '.join(f['fonti_mute'][:4])}."
    controlli.append(_controllo("fonti", "Tutte le fonti rispondono", ok, nota, _url("registro_log_fonti", "fonti")))
    # 3. integrità
    if not f["giorni_sigillati"]:
        ok, nota = None, "Nessun giorno ancora sigillato."
    elif f["non_integri"]:
        ok, nota = False, f"{f['non_integri']} giorn{'o' if f['non_integri'] == 1 else 'i'} non integr{'o' if f['non_integri'] == 1 else 'i'}."
    elif (f.get("giornaliero_fermo") or 0) > GIORNI_GIORNALIERO:
        ok, nota = False, f"Il controllo giornaliero dell'archivio non finisce da {f['giornaliero_fermo']} giorni."
    else:
        ok, nota = True, f"{f['giorni_sigillati']} giorni sigillati, nessuno alterato."
    controlli.append(_controllo("integrita", "Archivio integro", ok, nota,
                                _url("registro_log_archivio", "giorni", giorni="non_integri") if f["non_integri"]
                                else _url("registro_log_archivio", "giorni")))
    # 4. chiave del sigillo
    controlli.append(_controllo("chiave", "Sigilli con chiave (HMAC)", f["con_chiave"],
                                "Sigilli nuovi HMAC-SHA256." if f["con_chiave"]
                                else "Manca REGISTRO_LOG_CHIAVE_SIGILLO nel config/.env del server.",
                                _url("registro_log_archivio")))
    # 5. seconda copia
    if not f["copia_configurata"]:
        ok, nota = False, "Seconda copia non impostata (NAS o SharePoint)."
    elif f["da_copiare_vecchi"]:
        ok, nota = False, f"{f['da_copiare_vecchi']} sigilli di più di un giorno fa non ancora copiati."
    else:
        ok, nota = True, "Tutti i giorni chiusi sono nella seconda copia."
    controlli.append(_controllo("copia", "Seconda copia aggiornata", ok, nota,
                                _url("registro_log_archivio", "giorni", giorni="da_copiare")))
    # 6. ricevuta settimanale
    ok, nota = _ricevuta(imp, oggi)
    controlli.append(_controllo("ricevuta", "Ricevuta dei sigilli a chi non è amministratore", ok, nota,
                                _url("registro_log_fonti", "impostazioni")))
    # 7. amministratori di sistema
    problemi = []
    if not f["ads"]:
        problemi.append("nessun amministratore nominato")
    if f["ads_senza_documento"]:
        problemi.append(f"nomina non allegata: {', '.join(f['ads_senza_documento'][:3])}")
    if f["ads_revisione_scaduta"]:
        problemi.append(f"revisione scaduta: {', '.join(f['ads_revisione_scaduta'][:3])}")
    if f["senza_nomina"]:
        problemi.append(f"account privilegiati senza nomina: {', '.join(f['senza_nomina'][:3])}")
    controlli.append(_controllo("ads", "Amministratori nominati e rivisti", not problemi,
                                ("; ".join(problemi).capitalize() + ".") if problemi
                                else f"{len(f['ads'])} amministratori con nomina e revisione in corso.",
                                _url("registro_log_ads")))
    # 8. verifica annuale
    anno = f["anno_verifica"]
    if f["verifica"]:
        ok, nota = True, f"Verifica {anno} registrata il {f['verifica'].eseguita_il:%d/%m/%Y}: {f['verifica'].get_esito_display().lower()}."
    elif f["verifica_dovuta"]:
        ok, nota = False, f"Verifica {anno} non ancora registrata."
    else:
        ok, nota = None, f"Non dovuta per il {anno}: la raccolta è partita dopo."
    controlli.append(_controllo("verifica", "Verifica annuale degli amministratori", ok, nota,
                                _url("registro_log_verifica", anno=anno)))
    return {"controlli": controlli, "a_posto": sum(1 for c in controlli if c["ok"] is True),
            "non_valutabili": sum(1 for c in controlli if c["ok"] is None),
            "totale": len(controlli), "da_sistemare": sum(1 for c in controlli if c["ok"] is False)}


# ── Riquadri e «Da guardare» della Panoramica ────────────────────────────────

RIQUADRI = (
    # (codice, titolo, parametri della pagina Consulta, tono se > 0, sotto)
    ("falliti", "Falliti ai dispositivi", {"giorni": "1", "sezione": "falliti"}, "warning", "accessi non riusciti e account bloccati"),
    ("share", "Share negate", {"giorni": "1", "sezione": "share"}, "warning", "cartelle condivise rifiutate"),
    ("amministratori", "Attività degli amministratori", {"giorni": "1", "sezione": "amministratori"}, "", "account privilegiati e AdS"),
    ("gruppi", "Gruppi privilegiati modificati", {"giorni": "1", "sezione": "account", "categoria": "gruppo_privilegiato"},
     "critical", "aggiunte e tolte ai gruppi di amministratori"),
    ("critici", "Eventi critici", {"giorni": "1", "vista": "critici"}, "critical", "registri cancellati, audit, criteri"),
    ("fuori", "Accessi fuori orario", {"giorni": "1", "sezione": "accessi", "vista": "fuori"}, "warning", "sera, notte, fine settimana"),
)


def riquadri() -> list[dict]:
    """I 6 riquadri: ognuno conta con :func:`consulta.conta`, cioè le righe della pagina che apre."""
    out = []
    for codice, titolo, parametri, tono, sotto in RIQUADRI:
        n = consulta.conta(parametri)
        out.append({"codice": codice, "titolo": titolo, "n": n, "url": url_consulta(parametri),
                    "tono": tono if n else "", "sotto": sotto})
    return out


GIORNI_DA_GUARDARE = 7
QUANTI_DA_GUARDARE = 15
PARAMETRI_DA_GUARDARE = {"giorni": str(GIORNI_DA_GUARDARE)}


def da_guardare(giorni: int = GIORNI_DA_GUARDARE, quanti: int = QUANTI_DA_GUARDARE) -> dict:
    """Un fatto per riga: eventi importanti (critici, da guardare, amministratori fuori orario) uguali per
    tipo, account e sistema raggruppati, con quante volte e l'ultima ora. Silenziati esclusi."""
    from . import silenzi, spiegazioni
    from .models import EventoRegistro

    base = silenzi.escludi(EventoRegistro.objects.filter(quando__gte=timezone.now() - timedelta(days=giorni))
                           .exclude(categoria__in=regole.CATEGORIE_RISERVATE))
    importanti = base.filter(consulta.Q_IMPORTANTI)
    gruppi = (importanti.values("categoria", "account", "host")
              .annotate(n=Count("id"), ultimo=Max("quando"), ultimo_id=Max("id"),
                        critici=Count("id", filter=Q(gravita="high")), fuori=Count("id", filter=Q(fuori_orario=True)))
              .order_by("-critici", "-ultimo"))
    totale = gruppi.count()
    righe = []
    for g in gruppi[:quanti]:
        s = spiegazioni.spiegazione(g["categoria"])
        etichetta = regole.CATEGORIE.get(g["categoria"], (g["categoria"],))[0]
        righe.append({
            **g, "etichetta": etichetta, "host_breve": (g["host"] or "").split(".")[0],
            "spiegazione": " ".join(x for x in (s["cosa"], s["fare"]) if x),
            # Stessi vincoli del conteggio: solo gli importanti, account e sistema esatti (anche vuoti).
            "url": url_consulta({"giorni": str(giorni), "righe": "tutte", "vista": "importanti", "esatto": "1",
                                 "categoria": g["categoria"], "account": g["account"] or "", "host": g["host"] or ""}),
        })
    return {"righe": righe, "totale": totale, "giorni": giorni, "quanti": quanti}


# ── Requisiti R1-R17 (Conformità) ────────────────────────────────────────────

REQUISITI = (
    # (codice, riferimento, requisito, O/BP)
    ("R1", "Garante 2008 §4.5; FAQ 2009", "Registrare gli accessi degli amministratori di sistema (accessi, uscite, tentativi falliti)", "O"),
    ("R2", "Garante §4.5", "Ora, sistema ed evento descritto per ogni registrazione", "O"),
    ("R3", "Garante §4.5", "Registrazioni complete", "O"),
    ("R4", "Garante §4.5", "Registrazioni inalterabili e integrità verificabile", "O"),
    ("R5", "Garante §4.5", "Conservazione di almeno 6 mesi degli accessi degli amministratori", "O"),
    ("R6", "Garante §4.4", "Verifica almeno annuale dell'operato degli amministratori", "O"),
    ("R7", "Garante §4.3", "Elenco degli amministratori con ambiti e nomina", "O"),
    ("R8", "GDPR art. 32; Garante", "Gli amministratori non possono alterare i propri log", "O"),
    ("R9", "ISO 27001 A.8.15", "Tracciare chi consulta il registro", "BP"),
    ("R10", "GDPR art. 25", "Minimo privilegio per consultare il registro", "O"),
    ("R11", "GDPR art. 5.1.c/e", "Conservazione differenziata e minimizzazione", "O"),
    ("R12", "Specifica §2", "Log degli amministratori separati dalle operazioni sui dati", "BP"),
    ("R13", "ISO 27001 A.8.16", "Accessi anomali messi in evidenza e gestiti", "BP"),
    ("R14", "ISO 27001 A.8.17", "Orologi sincronizzati", "BP"),
    ("R15", "ISO 27001 A.5.28", "Evidenze documentali per l'audit", "BP"),
    ("R16", "GDPR art. 30", "Scheda per il registro dei trattamenti", "O"),
    ("R17", "Specifica §4", "Backup e prova di ripristino", "BP"),
)


def _stato(ok) -> str:
    return OK if ok is True else KO if ok is False else INFO


def requisiti(f: dict | None = None) -> list[dict]:
    from . import orologi
    from .models import EventoRegistro, FonteLog, ReportProdotto

    f = f or fatti()
    sem = {c["codice"]: c for c in semaforo(f)["controlli"]}
    imp, ora = f["imp"], f["ora"]
    attive = FonteLog.objects.filter(attiva=True)
    out = {}

    tipi = set(attive.values_list("tipo", flat=True))
    dc = attive.filter(ruolo="dc").exists()
    coperte = [n for n, c in (("controller di dominio", dc), ("Microsoft 365", FonteLog.TIPO_M365 in tipi),
                              ("SQL Server", attive.filter(audit_sql=True).exists()),
                              ("apparati via syslog", FonteLog.TIPO_SYSLOG in tipi),
                              ("portale", FonteLog.TIPO_HUB in tipi)) if c]
    mancanti = [n for n in ("controller di dominio", "Microsoft 365", "SQL Server", "apparati via syslog", "portale")
                if n not in coperte]
    out["R1"] = (OK if dc and not mancanti else ATTENZIONE if dc else KO,
                 (f"Fonti: {', '.join(coperte)}." if coperte else "Nessuna fonte.")
                 + (f" Non collegate: {', '.join(mancanti)}." if mancanti else "")
                 + " Console fisiche e apparati senza syslog restano fuori.", _url("registro_log_fonti", "fonti"))

    settimana = EventoRegistro.objects.filter(quando__gte=ora - timedelta(days=7))
    incompleti = settimana.filter(Q(host="", fonte_nome="") | Q(descrizione="")).count()
    out["R2"] = (OK if not incompleti else ATTENZIONE,
                 "Ultimi 7 giorni: ogni voce ha ora, sistema e descrizione." if not incompleti
                 else f"Ultimi 7 giorni: {incompleti} voci senza sistema o descrizione.",
                 url_consulta({"giorni": "7"}))

    if not sem["raccolta"]["ok"]:
        stato3, nota3 = KO, sem["raccolta"]["nota"]
    elif f["da_giustificare"]:
        stato3, nota3 = ATTENZIONE, f"{f['da_giustificare']} interruzioni di almeno {MINUTI_INTERRUZIONE} minuti senza giustificazione (ultimi 12 mesi)."
    else:
        stato3, nota3 = OK, "Il flusso degli amministratori tiene ogni riga: silenzi e doppioni toccano solo il catalogo."
    out["R3"] = (stato3, nota3, _url("registro_log_archivio", "interruzioni"))

    parti = [sem["integrita"]["nota"], sem["chiave"]["nota"], sem["ricevuta"]["nota"]]
    if sem["integrita"]["ok"] is False:
        stato4 = KO
    elif sem["chiave"]["ok"] and sem["ricevuta"]["ok"] and sem["copia"]["ok"]:
        stato4 = OK
    else:
        stato4 = ATTENZIONE
    out["R4"] = (stato4, " ".join(parti), _url("registro_log_archivio"))

    mesi_ads = flussi.mesi(flussi.ADS, imp)
    out["R5"] = (OK if mesi_ads >= 6 else KO,
                 f"Flusso amministratori: {mesi_ads} mesi (minimo 6, non riducibile)."
                 + (" Le copie su NAS o SharePoint si ripuliscono con la loro conservazione." if f["copia_configurata"] else ""),
                 _url("registro_log_conservazione"))
    out["R6"] = (_stato(sem["verifica"]["ok"]), sem["verifica"]["nota"], sem["verifica"]["prova"])
    out["R7"] = (_stato(sem["ads"]["ok"]), sem["ads"]["nota"], sem["ads"]["prova"])
    out["R8"] = (OK if f["con_chiave"] else ATTENZIONE,
                 "Categorie critiche non silenziabili; «Alleggerisci» tocca solo il catalogo; "
                 + ("sigilli con chiave." if f["con_chiave"] else "sigilli ancora senza chiave.")
                 + " Gli amministratori del dominio restano amministratori del server: lo mitiga la ricevuta.",
                 _url("registro_log_archivio"))
    from . import consultazioni

    attesa = consultazioni.in_attesa()
    out["R9"] = (OK if attesa < 500 and f["battito"]["vivo"] else ATTENZIONE,
                 f"Ogni consultazione va nel flusso «consultazioni» dell'archivio; {attesa} in attesa di scrittura.",
                 _url("registro_log_report", "report"))
    out["R10"] = (OK, "Permesso a sé «Consultare il registro accessi»; indagini, archivio e impostazioni solo a chi configura. "
                      "Va assegnato ai ruoli (Sincronizza permessi).", "")
    riservati_senza_conferma = (not imp.controlli_lavoratori_ok) and attive.filter(
        Q(audit_stampe=True) | Q(audit_usb=True) | ~Q(audit_file="")).exists()
    out["R11"] = (KO if riservati_senza_conferma else OK if f["flussi_attivi"] else ATTENZIONE,
                  "File, stampe o USB raccolti senza la conferma art. 4 L. 300/1970." if riservati_senza_conferma
                  else ("Un file e una durata per flusso; share: solo i rifiuti." if f["flussi_attivi"]
                        else "I flussi partono con il raccoglitore aggiornato: per ora c'è solo lo storico."),
                  _url("registro_log_conservazione"))
    out["R12"] = (OK if f["flussi_attivi"] else ATTENZIONE,
                  "Flussi separati «Amministratori» e «Riservati», ognuno con catena e sigillo." if f["flussi_attivi"]
                  else "Flussi separati non ancora scritti.", _url("registro_log_conservazione"))
    out["R13"] = (OK if f["battito"]["vivo"] else ATTENZIONE,
                  "Alert su raffiche di falliti e di share negate, amministratori fuori orario, privilegiati senza nomina, "
                  "criteri del dominio, Paesi insoliti.", url_consulta({"giorni": "7", "sezione": "falliti"}))
    tab = orologi.tabella()
    sfasati = [r for r in tab if r["sfasato"]]
    out["R14"] = (INFO if not tab else ATTENZIONE if sfasati else OK,
                  "Nessuna misura ancora." if not tab else
                  (f"{len(sfasati)} fonti oltre {orologi.SOGLIA_S} s: {', '.join(r['fonte'].nome for r in sfasati[:3])}."
                   if sfasati else f"{len(tab)} fonti misurate, tutte entro {orologi.SOGLIA_S} s."),
                  _url("registro_log_conformita", "orologi"))
    ultimo_report = ReportProdotto.objects.order_by("-creato_il").first()
    from .models import InvioReport

    invii_accesi = InvioReport.objects.filter(attivo=True).count()
    out["R15"] = (OK if ultimo_report and ultimo_report.creato_il >= ora - timedelta(days=365) else INFO,
                  (f"Ultimo report prodotto il {timezone.localtime(ultimo_report.creato_il):%d/%m/%Y}." if ultimo_report
                   else "Nessun report ancora prodotto.")
                  + (f" Invii programmati accesi: {invii_accesi}." if invii_accesi else " Nessun invio programmato acceso."),
                  _url("registro_log_report"))
    out["R16"] = (OK, "Scheda pronta da riportare nel registro dei trattamenti del titolare.",
                  _url("registro_log_conservazione", "trattamento"))
    bk = backup()
    out["R17"] = (bk["stato"], bk["nota"], _url("registro_log_conservazione", "backup"))

    righe = []
    for codice, riferimento, testo, tipo in REQUISITI:
        stato, nota, prova = out[codice]
        righe.append({"codice": codice, "riferimento": riferimento, "requisito": testo, "tipo": tipo,
                      "stato": stato, "nota": nota, "prova": prova})
    return righe


def conta_requisiti(righe) -> dict:
    return {s: sum(1 for r in righe if r["stato"] == s) for s in (OK, ATTENZIONE, KO, INFO)}


# ── R16 scheda del trattamento, R17 backup ───────────────────────────────────


def trattamento(imp=None) -> dict:
    """La scheda del trattamento «log di sistema» da riportare nel registro dei trattamenti (art. 30 GDPR)."""
    from .models import Impostazioni

    imp = imp or Impostazioni.corrente()
    tab = flussi.tabella(imp)
    return {
        "voci": [
            ("Trattamento", "Registro degli accessi ai sistemi informatici (log di sistema)"),
            ("Finalità", "Adempiere al provvedimento del Garante sugli amministratori di sistema (27/11/2008); sicurezza "
                         "dei sistemi (art. 32 GDPR, ISO/IEC 27001 A.8.15-A.8.17); indagini su un furto rilevato."),
            ("Categorie di interessati", "Dipendenti, collaboratori e fornitori con un account sui sistemi aziendali; "
                                         "amministratori di sistema."),
            ("Categorie di dati", "Account, nome del sistema, indirizzo IP, data e ora, tipo di operazione ed esito. "
                                  "Nessun contenuto di file o mail; il nome dei documenti stampati non viene salvato."),
            ("Destinatari", "Chi ha il permesso «Consultare il registro accessi»; chi verifica l'operato degli "
                            "amministratori; auditor; autorità su richiesta. Ricevuta dei sigilli a persone che non sono "
                            "amministratori."),
            ("Trasferimenti extra UE", "Solo se la seconda copia è su SharePoint fuori dall'Unione: da verificare nel contratto."
                                       if imp.copia_sharepoint else "Nessuno: archivio e copia restano in azienda."),
            ("Misure di sicurezza", "Archivio a file con catena di impronte e sigillo giornaliero"
                                    + (" con chiave (HMAC-SHA256)" if archivio.chiave_sigillo() else "")
                                    + "; seconda copia; consultazioni registrate in un flusso sigillato; minimo privilegio."),
            ("Durata", "; ".join(f"{r['etichetta']}: {r['mesi']} mesi" for r in tab) + "."),
        ],
        "flussi": tab,
    }


def backup() -> dict:
    """Ultimo backup del database del registro, ultima copia dell'archivio, ultima prova di ripristino."""
    from . import spazio
    from .models import ProvaRipristino, SigilloGiorno

    ora = timezone.now()
    run = spazio.ultimo_backup()
    db_separato = spazio.alias() != "default"
    ultimo_backup = getattr(run, "started_at", None) if run else None
    ultima_copia = SigilloGiorno.objects.filter(copia_il__isnull=False).order_by("-copia_il").values_list(
        "copia_il", flat=True).first()
    prova = ProvaRipristino.objects.first()
    problemi = []
    if db_separato and (not ultimo_backup or ultimo_backup < ora - timedelta(days=GIORNI_BACKUP)):
        problemi.append("backup del database del registro non recente")
    if not ultima_copia or ultima_copia < ora - timedelta(days=2):
        problemi.append("seconda copia dell'archivio non recente")
    prova_valida = bool(prova and prova.esito == "ok"
                        and prova.eseguita_il >= timezone.localdate() - timedelta(days=round(MESI_PROVA_RIPRISTINO * 30.44)))
    if not prova_valida:
        problemi.append(f"nessuna prova di ripristino riuscita negli ultimi {MESI_PROVA_RIPRISTINO} mesi")
    return {
        "db_separato": db_separato, "ultimo_backup": ultimo_backup, "run": run, "ultima_copia": ultima_copia,
        "prova": prova, "prove": list(ProvaRipristino.objects.all()[:20]),
        "stato": OK if not problemi else ATTENZIONE,
        "nota": ("; ".join(problemi).capitalize() + ".") if problemi else "Backup, copia e prova di ripristino in regola.",
    }
