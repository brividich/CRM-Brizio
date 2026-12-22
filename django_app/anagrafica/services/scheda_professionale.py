"""Scheda professionale del dipendente: l'elenco unico delle sue sessioni formative.

Una riga per ogni fatto formativo della persona, da tre fonti:

- le righe delle sessioni formative (RAM/RAC): pregressa, apprendimento, corso;
- le edizioni dei corsi a cui è iscritta senza una sessione formativa (obbligatori, sicurezza, rinnovi);
- i completamenti a libretto senza edizione (storico importato, e-learning, link aperto).

Un'edizione già collegata a una riga di sessione compare una volta sola, nella riga.
Sola lettura: nessun dato nasce qui.
"""
from __future__ import annotations

from django.urls import reverse
from django.utils import timezone

from ..models import TrainingEmployeeRecord, TrainingEnrollment
from ..models_sessioni import SessioneRiga as Riga
from ..models_skillmatrix import numero_competenza

TIPI = {"C": "Corso", "A": "Apprendimento", "P": "Pregressa"}
STATI = {"in_corso": "In corso", "ritardo": "In ritardo", "fatta": "Conclusa", "negativa": "Non superata"}
TONI = {"in_corso": "warning", "ritardo": "danger", "fatta": "ok", "negativa": "danger"}


def _periodo(dal, al) -> str:
    if dal and al and dal != al:
        return f"{dal:%d/%m/%Y} – {al:%d/%m/%Y}"
    return f"{(dal or al):%d/%m/%Y}" if (dal or al) else "—"


def _da_righe(legacy_id: int, dati=None) -> tuple[list[dict], set[int]]:
    out, edizioni = [], set()
    for r in _dati(legacy_id, dati).righe:
        s = r.sessione
        if r.edizione_id:
            edizioni.add(r.edizione_id)
        if r.modalita == "A":
            dal, al, evidenza = r.dal, r.al or r.fine_prevista, f"Tutor {r.tutor_nome or 'da indicare'}" + (f" · {r.ore} ore" if r.ore else "")
        elif r.modalita == "C":
            dal = r.edizione.data_inizio if r.edizione_id else r.data_corso
            al = r.edizione.data_fine if r.edizione_id else (r.data_corso or r.fine_prevista)
            evidenza = (f"{r.corso.codice} · {r.corso.titolo}" if r.corso_id else r.docente_ente) or "Corso da indicare"
        elif r.modalita == "P":
            dal = al = r.data_verifica
            evidenza = r.descrizione or "Verifica da descrivere"
        else:
            dal = al = None
            evidenza = "Modalità da scegliere"
        if r.fatta:
            stato = "fatta"
        elif s.stato == "negativa":
            stato = "negativa"
        else:
            stato = "ritardo" if r.in_ritardo else "in_corso"
        data = al or dal or timezone.localtime(s.aperta_il).date()
        out.append({"data": data, "periodo": _periodo(dal, al), "tipo": r.modalita, "tipo_nome": TIPI.get(r.modalita, "Da assegnare"),
                    "cosa": r.competenza_nome, "evidenza": evidenza, "origine": s.codice,
                    "origine_sotto": s.richiesta.codice, "url": reverse("anagrafica:sessione", args=[s.pk]),
                    "livello": numero_competenza(r.livello_raggiunto), "stato": stato, "scadenza": None,
                    "voce_id": r.voce_id, "catalogo_id": r.catalogo_id,
                    "fine_prevista": r.fine_prevista if not r.fatta else None})
    return out, edizioni


def _da_iscrizioni(legacy_id: int, gia: set[int]) -> tuple[list[dict], set[int]]:
    out, viste = [], set()
    iscrizioni = (TrainingEnrollment.objects.filter(legacy_anagrafica_id=legacy_id).exclude(sessione__stato="ANNULLATA")
                  .exclude(stato="RITIRATO").exclude(sessione_id__in=gia).select_related("sessione__corso"))
    oggi = timezone.localdate()
    for i in iscrizioni:
        e = i.sessione
        viste.add(e.pk)
        record = getattr(i, "record_completamento", None)
        if i.stato == "COMPLETATO" and i.idoneo is not False:
            stato = "fatta"
        elif i.stato in ("NON_IDONEO", "ASSENTE") or i.idoneo is False:
            stato = "negativa"
        else:
            stato = "ritardo" if e.data_fine and e.data_fine < oggi else "in_corso"
        out.append({"data": e.data_fine or e.data_inizio, "periodo": _periodo(e.data_inizio, e.data_fine), "tipo": "C",
                    "tipo_nome": "Corso", "cosa": e.corso.titolo, "evidenza": (e.erogatore_display or "") or e.get_modalita_display(),
                    "origine": e.codice_sessione, "origine_sotto": f"Corso {e.corso.codice}",
                    "url": reverse("anagrafica:formazione_sessione_detail", args=[e.pk]),
                    "livello": "", "stato": stato, "scadenza": record.data_scadenza if record else None,
                    "fine_prevista": e.data_fine if stato in ("in_corso", "ritardo") else None})
    return out, viste


def _da_libretto(legacy_id: int, gia: set[int]) -> list[dict]:
    out = []
    record = (TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=legacy_id, enrollment__isnull=True)
              .exclude(sessione_id__in=gia).select_related("corso"))
    for r in record:
        out.append({"data": r.data_completamento, "periodo": _periodo(r.data_completamento, None), "tipo": "C",
                    "tipo_nome": "Corso", "cosa": r.course_title_snapshot or r.corso.titolo,
                    "evidenza": f"{r.ore_frequentate.normalize():f} ore" if r.ore_frequentate else "Completamento a libretto",
                    "origine": "Libretto", "origine_sotto": f"Corso {r.course_code_snapshot or r.corso.codice}",
                    "url": "", "livello": "", "stato": "fatta" if r.idoneo else "negativa",
                    "scadenza": r.data_scadenza, "fine_prevista": None})
    return out


def sessioni_formative(legacy_id: int, dati=None) -> list[dict]:
    """Tutti i fatti formativi della persona, i più recenti prima."""
    righe, edizioni = _da_righe(legacy_id, dati)
    iscrizioni, viste = _da_iscrizioni(legacy_id, edizioni)
    tutte = righe + iscrizioni + _da_libretto(legacy_id, edizioni | viste)
    oggi = timezone.localdate()
    for x in tutte:
        x["stato_nome"], x["tono"] = STATI[x["stato"]], TONI[x["stato"]]
        x["anno"] = x["data"].year if x["data"] else None
        x["scaduta"] = bool(x["scadenza"]) and x["scadenza"] < oggi
    tutte.sort(key=lambda x: (x["data"] is not None, x["data"]), reverse=True)
    return tutte


FILTRI = {
    "corso": ("Corsi", lambda x: x["tipo"] == "C"),
    "apprendimento": ("Apprendimento", lambda x: x["tipo"] == "A"),
    "pregressa": ("Pregresse", lambda x: x["tipo"] == "P"),
    "in_corso": ("In corso", lambda x: x["stato"] in ("in_corso", "ritardo")),
    "ritardo": ("In ritardo", lambda x: x["stato"] == "ritardo"),
}


# --- Variante C: una tabella sola, una riga per persona, e i pannelli della scheda laterale ---------------------

def visibili(a) -> set[int]:
    """Le persone che l'attore può vedere: tutte per Qualità e HR, il team per il responsabile, sé stesso."""
    from ..models import DipendenteAnagraficaAziendale

    if a.gestione:
        return set(DipendenteAnagraficaAziendale.objects.filter(data_cessazione__isnull=True)
                   .values_list("legacy_anagrafica_id", flat=True))
    return set(a.team) | ({a.legacy_id} if a.legacy_id else set())


def elenco(ids) -> list[dict]:
    """Una riga per persona: ruolo, reparto, responsabile, mansioni. Quattro letture in tutto."""
    from django.db.models import Q

    from ..models import AbilitazioneMacchina, DipendenteRuoloOperativo
    from . import capo_team, esplora_semplice as es
    from .reparto_canonico import build_area_canonica_map
    from .struttura_vista import _nomi

    ids = sorted(ids)
    capi = capo_team.mappa_capi_in_cache()
    nomi = _nomi(ids + [c for c in {capi.get(i) for i in ids} if c])
    aree = build_area_canonica_map(ids)
    oggi = timezone.localdate()
    ruoli: dict[int, list] = {}
    for r in (DipendenteRuoloOperativo.objects.filter(legacy_anagrafica_id__in=ids)
              .filter(Q(data_fine__isnull=True) | Q(data_fine__gte=oggi)).select_related("ruolo")):
        ruoli.setdefault(r.legacy_anagrafica_id, []).append({"id": r.ruolo_id, "nome": r.ruolo.nome})
    mansioni: dict[int, list] = {}
    for ab in (AbilitazioneMacchina.objects.filter(legacy_anagrafica_id__in=ids, in_lista=True, competenza__isnull=False)
               .select_related("competenza")):
        mansioni.setdefault(ab.legacy_anagrafica_id, []).append({
            "id": ab.pk, "nome": ab.competenza.nome, "livello": es.livello(ab.livello),
            "sospesa": ab.stato == AbilitazioneMacchina.STATO_SOSPESA})
    out = []
    for i in ids:
        if i not in nomi:
            continue
        area, capo = aree.get(i), capi.get(i)
        out.append({"id": i, "nome": nomi[i],
                    "ruoli": sorted(ruoli.get(i, []), key=lambda x: x["nome"].casefold()),
                    "reparto": {"id": area.pk, "nome": area.nome} if area else None,
                    "responsabile": {"id": capo, "nome": nomi.get(capo) or f"#{capo}"} if capo else None,
                    "mansioni": sorted(mansioni.get(i, []), key=lambda x: x["nome"].casefold())})
    out.sort(key=lambda x: x["nome"].casefold())
    return out


def mansioni_persona(legacy_id: int) -> list[dict]:
    """Le mansioni della persona con le competenze richieste: livello che ha accanto a quello che serve."""
    from ..models import AbilitazioneMacchina
    from . import esplora_semplice as es
    from . import mansionario_competenze as mc

    out = []
    for r in mc.scheda_persona(legacy_id)["righe"]:
        ab, val = r["abilitazione"], r["valutazione"]
        if ab.stato == AbilitazioneMacchina.STATO_SOSPESA:
            stato, tono = "Sospesa", "neutral"
        else:
            stato, tono = val.esito_label, es._TONI[val.esito]
        out.append({"id": ab.pk, "mansione_id": r["mansione"].pk, "nome": r["mansione"].nome,
                    "livello": es.livello(ab.livello), "stato": stato, "tono": tono,
                    "competenze": [{"id": v["voce"].pk, "catalogo_id": v["voce"].catalogo_id, "nome": v["voce"].nome,
                                    "livello": es.livello_competenza(v["livello"]), "richiesto": es.livello_competenza(v["minimo"]),
                                    "sotto": v["sotto"], "manca": v["requisito"],
                                    "corso_id": v["voce"].corso_id, "qualifica_id": v["voce"].qualifica_id,
                                    "qualifica_nome": v["voce"].qualifica.nome if v["voce"].qualifica_id else ""}
                                   for v in val.voci]})
    return out


def storico_competenza(legacy_id: int, voce_id: int, catalogo_id) -> list:
    from django.db.models import Q

    from ..models import ValutazioneCompetenzaStorico

    regola = Q(voce_id=voce_id) | (Q(catalogo_id=catalogo_id) if catalogo_id else Q(pk__in=[]))
    return list(ValutazioneCompetenzaStorico.objects.filter(regola, legacy_anagrafica_id=legacy_id)
                .order_by("-valutato_il")[:10])


# --- Cartella professionale: le tabelle sotto le sei righe (layout della Qualità) ---------------------------------

MODI = {"P": "Pregressa", "A": "Apprendimento", "C": "Corso"}
SCALA = "ILUO"


def _passo(livello: dict) -> int:
    """Posizione sulla scala: 0-3 per le competenze, I/L/U/O per le mansioni."""
    codice = livello["codice"]
    return int(codice) if codice.isdigit() else SCALA.find(codice)


def metro(livello: dict | None, richiesto: dict | None = None) -> list[dict]:
    """La scala dei livelli a tacche: quelle raggiunte piene, quella richiesta segnata."""
    ha = _passo(livello) if livello else -1
    serve = _passo(richiesto) if richiesto else -1
    scala = "0123" if (livello or richiesto or {"codice": "I"})["codice"].isdigit() else SCALA
    return [{"codice": c, "pieno": i <= ha, "richiesto": i == serve} for i, c in enumerate(scala)]


class Dati:
    """Le letture di una persona fatte una volta sola per pagina: richieste e righe delle sessioni formative.

    Le funzioni della scheda le ricevono con ``dati=``; senza, le rileggono da sole (stesso risultato).
    """

    def __init__(self, legacy_id: int):
        self.legacy_id = legacy_id
        self._richieste = self._righe = None

    @property
    def richieste(self) -> list:
        """Tutte le richieste sulla persona, dalla più vecchia."""
        if self._richieste is None:
            self._richieste = list(_richieste_persona(self.legacy_id).order_by("creata_il", "pk"))
        return self._richieste

    @property
    def righe(self) -> list:
        """Le righe di sessione della persona (escluse le «già presenti»), dalla sessione più vecchia."""
        if self._righe is None:
            self._righe = list(Riga.objects.filter(legacy_anagrafica_id=self.legacy_id)
                               .exclude(stato=Riga.STATO_GIA_PRESENTE)
                               .select_related("sessione__richiesta__mansione", "corso", "edizione")
                               .order_by("sessione__aperta_il", "pk"))
        return self._righe


def _dati(legacy_id: int, dati) -> "Dati":
    return dati if dati is not None and dati.legacy_id == legacy_id else Dati(legacy_id)


def _richieste_persona(legacy_id: int):
    from django.db.models import Q

    from ..models_richieste import RichiestaCompetenze as R

    return (R.objects.filter(Q(legacy_anagrafica_id=legacy_id) | Q(partecipanti__legacy_anagrafica_id=legacy_id))
            .select_related("mansione", "competenza", "sessione").prefetch_related("partecipanti").distinct())


def _sessione_di(richiesta) -> dict | None:
    s = getattr(richiesta, "sessione", None)
    if s is None:
        return None
    return {"codice": s.codice, "url": reverse("anagrafica:sessione", args=[s.pk]), "stato": s.get_stato_display(),
            "aperta": s.stato in s.STATI_APERTI, "negativa": s.stato == s.STATO_NEGATIVA,
            "chiusa_il": timezone.localtime(s.chiusa_il).date() if s.chiusa_il else None}


def cartella_mansionario(legacy_id: int, mansioni: list[dict], dati=None) -> list[dict]:
    """Una riga per mansione con la sessione formativa che l'ha data (l'ultima richiesta di assegnazione)."""
    from ..models_richieste import RichiestaCompetenze as R

    per_mansione: dict[int, dict] = {}
    linea = None
    richieste = _dati(legacy_id, dati).richieste
    for r in (x for x in richieste if x.tipo == R.TIPO_LINEA):
        s = _sessione_di(r)
        if s is not None and not s["negativa"]:
            linea = s
    for r in (x for x in richieste if x.tipo == R.TIPO_AGGIUNTA and x.mansione_id):
        s = _sessione_di(r)
        if s is not None and not s["negativa"]:
            per_mansione[r.mansione_id] = s
    out = []
    for m in mansioni:
        sua = per_mansione.get(m["mansione_id"])
        s = sua or linea
        sospesa = m["stato"] == "Sospesa"
        fatte = sum(1 for c in m["competenze"] if c["livello"] and not c["sotto"] and not c["manca"])
        tot = len(m["competenze"])
        out.append({**m, "sessione": s, "stato_mansione": "Sospesa" if sospesa else "Attiva", "sospesa": sospesa,
                    "metro": metro(m["livello"]), "fatte": fatte, "tot": tot, "pct": round(100 * fatte / tot) if tot else 0,
                    "in_formazione": bool(sua and sua["aperta"]) and not sospesa})
    return out


def cartella_competenze(legacy_id: int, mansioni: list[dict], dati=None) -> list[dict]:
    """Le competenze della persona una volta sola, con l'ultima sessione formativa che le ha valutate.

    Una competenza già acquisita con una formazione aperta per salire di livello ha una seconda riga «in formazione».
    """
    from . import esplora_semplice as es

    voci: dict[tuple, dict] = {}
    for m in mansioni:
        for c in m["competenze"]:
            chiave = ("v", c["id"])
            if chiave not in voci:
                voci[chiave] = {"nome": c["nome"], "livello": c["livello"], "voce_id": c["id"], "catalogo_id": c["catalogo_id"],
                                "mansione_ab": m["id"], "richiesto": c["richiesto"], "sotto": bool(c["sotto"] or c["manca"]),
                                "manca": c["manca"], "corso_id": c.get("corso_id")}
    righe = _dati(legacy_id, dati).righe
    per_catalogo = {v["catalogo_id"]: k for k, v in voci.items() if v["catalogo_id"]}
    chiuse: dict[tuple, Riga] = {}
    aperte: dict[tuple, Riga] = {}
    for r in righe:
        chiave = ("v", r.voce_id) if ("v", r.voce_id) in voci else per_catalogo.get(r.catalogo_id)
        if chiave is None:
            chiave = ("r", r.voce_id or r.catalogo_id or r.competenza_nome)
            voci.setdefault(chiave, {"nome": r.competenza_nome, "livello": None, "voce_id": None, "catalogo_id": None,
                                     "mansione_ab": None})
        if r.fatta:
            chiuse[chiave] = r
        elif r.sessione.stato in r.sessione.STATI_APERTI:
            aperte[chiave] = r

    def riga(v: dict, r: Riga | None, *, formazione: bool) -> dict:
        livello = es.livello_competenza(r.livello_richiesto) if formazione and r else (v["livello"] or (es.livello_competenza(r.livello_raggiunto) if r else None))
        return {"nome": v["nome"], "livello": livello, "modo": r.modalita if r else "", "modo_nome": MODI.get(r.modalita, "") if r else "",
                "valutata_il": timezone.localtime(r.valutato_il).date() if r and r.valutato_il and not formazione else None,
                "sessione": {"codice": r.sessione.codice, "url": reverse("anagrafica:sessione", args=[r.sessione_id])} if r else None,
                "formazione": formazione, "voce_id": v["voce_id"], "mansione_ab": v["mansione_ab"],
                "metro": metro(livello, v.get("richiesto")), "richiesto": v.get("richiesto"),
                "sotto": bool(v.get("sotto")) and not formazione,
                "manca": v.get("manca") or "", "corso_id": v.get("corso_id") if v.get("manca", "").startswith("corso") else None,
                "acquisita": bool(v["livello"]) or bool(r and r.fatta)}

    out = []
    for chiave, v in voci.items():
        chiusa, aperta = chiuse.get(chiave), aperte.get(chiave)
        if v["livello"] or chiusa:
            out.append(riga(v, chiusa, formazione=False))
            if aperta:
                out.append(riga(v, aperta, formazione=True))
        elif aperta:
            out.append(riga(v, aperta, formazione=True))
        else:
            out.append(riga(v, None, formazione=False))
    out.sort(key=lambda x: (x["nome"].casefold(), x["formazione"]))
    return out


def cartella_sessioni(legacy_id: int, dati=None) -> list[dict]:
    """Una riga per sessione formativa della persona, la più recente prima."""
    gruppi: dict[int, dict] = {}
    for r in sorted(_dati(legacy_id, dati).righe, key=lambda x: (x.ordine, x.pk)):
        s = r.sessione
        g = gruppi.setdefault(s.pk, {
            "codice": s.codice, "url": reverse("anagrafica:sessione", args=[s.pk]), "aperta_il": s.aperta_il,
            "chiusa_il": timezone.localtime(s.chiusa_il).date() if s.chiusa_il else None,
            "causale": s.richiesta.get_tipo_display(), "mansione": s.richiesta.mansione.nome if s.richiesta.mansione_id else "",
            "competenze": [], "modi": [], "corsi": [], "valutatori": [], "stato": s.get_stato_display(),
            "aperta": s.stato in s.STATI_APERTI, "negativa": s.stato == s.STATO_NEGATIVA,
            "ram": "" if s.richiesta.tipo == "linea" else s.richiesta.codice,
            "ram_url": reverse("anagrafica:richiesta", args=[s.richiesta_id])})
        g["competenze"].append(r.competenza_nome)
        for lista, valore in ((g["modi"], r.modalita), (g["corsi"], r.corso.codice if r.corso_id else ""),
                              (g["valutatori"], r.valutato_da_nome)):
            if valore and valore not in lista:
                lista.append(valore)
    out = sorted(gruppi.values(), key=lambda g: g["aperta_il"], reverse=True)
    for g in out:
        g["modi"] = "+".join(m for m in "PAC" if m in g["modi"])
    return out


def cartella_richieste(legacy_id: int, a, dati=None) -> list[dict]:
    """Le richieste (RAM e RAC) sulla persona che l'attore può vedere, la più recente prima."""
    from . import richieste as rq

    out = []
    for r in reversed([x for x in _dati(legacy_id, dati).richieste if x.tipo != "linea"]):
        if not rq.puo_vedere(a, r):
            continue
        gap = sum(1 for x in rq.fabbisogno(r) if not x["presente"]) if r.tipo == r.TIPO_AGGIUNTA and r.aperta else None
        out.append({"codice": r.codice, "url": reverse("anagrafica:richiesta", args=[r.pk]),
                    "data": timezone.localtime(r.creata_il).date(), "tipo": r.get_tipo_display(), "oggetto": r.oggetto,
                    "richiedente": r.richiedente_nome, "motivo": r.motivazione, "gap": gap, "stato": r.get_stato_display(),
                    "respinta": r.stato == r.STATO_RESPINTA, "in_attesa": r.stato == r.STATO_IN_APPROVAZIONE,
                    "approvatore": r.deciso_da_nome or (rq.sigla_approva(r) if r.stato == r.STATO_IN_APPROVAZIONE else ""),
                    "decisa_il": timezone.localtime(r.decisa_il).date() if r.decisa_il else None,
                    "sessione": _sessione_di(r)})
    return out


def mansioni_attivabili(legacy_id: int, mansioni: list[dict]) -> list[dict]:
    """Mansioni non assegnate di cui la persona ha già tutte le competenze al livello richiesto.

    Solo una segnalazione: per assegnarla serve una richiesta approvata.
    """
    from ..models import SkillMatrixConfig, VoceMacchinaCatalogo, ordinale_livello
    from .mansionario_competenze import richiesto
    from . import competenze_catalogo

    noti = competenze_catalogo.livelli_persona(legacy_id)
    config = SkillMatrixConfig.get_instance()
    if not noti:
        return []
    sue = {m["mansione_id"] for m in mansioni}
    per_mansione: dict[int, list] = {}
    from .mansionario_struttura import TIPI_MANSIONE

    voci = (VoceMacchinaCatalogo.objects.filter(attiva=True, mansione__attiva=True, mansione__tipo__in=TIPI_MANSIONE)
            .exclude(mansione_id__in=sue).select_related("mansione"))
    for v in voci:
        per_mansione.setdefault(v.mansione_id, []).append(v)
    out = []
    for voci_ in per_mansione.values():
        if all(v.catalogo_id and ordinale_livello(noti.get(v.catalogo_id, "")) >= ordinale_livello(richiesto(v, config))
               for v in voci_):
            out.append({"mansione_id": voci_[0].mansione_id, "nome": voci_[0].mansione.nome, "competenze": len(voci_)})
    out.sort(key=lambda x: x["nome"].casefold())
    return out


def cartella_qualifiche(legacy_id: int, mansioni: list[dict] | None = None) -> list[dict]:
    """Le qualifiche della persona: durata, rilascio, scadenza, stato. Prima le mancanti e le scadute, poi per scadenza.

    Con ``mansioni`` ogni qualifica dice a quali competenze delle sue mansioni serve, e le qualifiche
    richieste che la persona non ha entrano come «Mancante»: è lo stesso requisito formale che tiene
    la competenza a «I» nel Mansionario.
    """
    from ..models import DipendenteQualifica

    serve: dict[int, list[str]] = {}
    nomi: dict[int, str] = {}
    for m in mansioni or []:
        for c in m["competenze"]:
            if c.get("qualifica_id"):
                nomi[c["qualifica_id"]] = c["qualifica_nome"]
                lista = serve.setdefault(c["qualifica_id"], [])
                if c["nome"] not in lista:
                    lista.append(c["nome"])
    out, ha = [], set()
    for q in DipendenteQualifica.objects.filter(legacy_anagrafica_id=legacy_id).select_related("tipo"):
        ha.add(q.tipo_id)
        if q.is_scaduta:
            stato, tono = "Scaduta", "danger"
        elif q.in_scadenza:
            stato, tono = "In scadenza", "warning"
        else:
            stato, tono = "Attiva", "ok"
        out.append({"nome": q.tipo.nome, "durata": q.tipo.durata_mesi, "rilascio": q.data_conseguimento,
                    "scadenza": q.data_scadenza, "stato": stato, "tono": tono, "scaduta": q.is_scaduta, "mancante": False,
                    "ente": q.ente, "numero": q.numero, "verificata": q.verificata, "documento": bool(q.documento),
                    "serve_per": serve.get(q.tipo_id, [])})
    for tipo_id, competenze in serve.items():
        if tipo_id not in ha:
            out.append({"nome": nomi[tipo_id], "durata": None, "rilascio": None, "scadenza": None, "stato": "Mancante",
                        "tono": "danger", "scaduta": False, "mancante": True, "ente": "", "numero": "", "verificata": False,
                        "documento": False, "serve_per": competenze})
    out.sort(key=lambda x: (not x["mancante"], not x["scaduta"], x["scadenza"] is None, x["scadenza"] or 0, x["nome"].casefold()))
    return out


def mansioni_revocate(legacy_id: int, mansioni: list[dict], a=None, dati=None) -> list[dict]:
    """Mansioni tolte con una richiesta di rimozione approvata e non più riassegnate: lo stato «Revocata».

    La rimozione cancella l'abilitazione dalla skill matrix: la traccia resta nella richiesta, e da lì si legge.
    """
    from ..models_richieste import RichiestaCompetenze as R
    from . import richieste as rq

    sue = {m["mansione_id"] for m in mansioni}
    ultime: dict[int, R] = {}
    rimozioni = [x for x in _dati(legacy_id, dati).richieste
                 if x.tipo == R.TIPO_RIMOZIONE and x.stato in (R.STATO_APPROVATA, R.STATO_EVASA) and x.mansione_id]
    for r in sorted(rimozioni, key=lambda x: (x.decisa_il is not None, x.decisa_il, x.pk)):
        ultime[r.mansione_id] = r
    out = []
    for mansione_id, r in ultime.items():
        if mansione_id in sue:
            continue
        out.append({"mansione_id": mansione_id, "nome": r.mansione.nome, "codice": r.codice, "motivo": r.motivazione,
                    "url": reverse("anagrafica:richiesta", args=[r.pk]) if a is None or rq.puo_vedere(a, r) else "",
                    "revocata_il": timezone.localtime(r.decisa_il).date() if r.decisa_il else None,
                    "da": r.deciso_da_nome})
    out.sort(key=lambda x: x["nome"].casefold())
    return out
