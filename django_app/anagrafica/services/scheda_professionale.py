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

TIPI = {"C": "Corso", "A": "Apprendimento", "P": "Pregressa"}
STATI = {"in_corso": "In corso", "ritardo": "In ritardo", "fatta": "Conclusa", "negativa": "Non superata"}
TONI = {"in_corso": "warning", "ritardo": "danger", "fatta": "ok", "negativa": "danger"}


def _periodo(dal, al) -> str:
    if dal and al and dal != al:
        return f"{dal:%d/%m/%Y} – {al:%d/%m/%Y}"
    return f"{(dal or al):%d/%m/%Y}" if (dal or al) else "—"


def _da_righe(legacy_id: int) -> tuple[list[dict], set[int]]:
    out, edizioni = [], set()
    righe = (Riga.objects.filter(legacy_anagrafica_id=legacy_id).exclude(stato=Riga.STATO_GIA_PRESENTE)
             .select_related("sessione__richiesta", "corso", "edizione"))
    for r in righe:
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
                    "livello": r.livello_raggiunto, "stato": stato, "scadenza": None,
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


def sessioni_formative(legacy_id: int) -> list[dict]:
    """Tutti i fatti formativi della persona, i più recenti prima."""
    righe, edizioni = _da_righe(legacy_id)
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
                                    "livello": es.livello(v["livello"]), "richiesto": es.livello(v["minimo"]),
                                    "sotto": v["sotto"], "manca": v["requisito"]} for v in val.voci]})
    return out


def storico_competenza(legacy_id: int, voce_id: int, catalogo_id) -> list:
    from django.db.models import Q

    from ..models import ValutazioneCompetenzaStorico

    regola = Q(voce_id=voce_id) | (Q(catalogo_id=catalogo_id) if catalogo_id else Q(pk__in=[]))
    return list(ValutazioneCompetenzaStorico.objects.filter(regola, legacy_anagrafica_id=legacy_id)
                .order_by("-valutato_il")[:10])
