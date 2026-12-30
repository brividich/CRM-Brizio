"""Richieste su mansioni e competenze: chi può chiedere, chi approva, che cosa cambia.

Specifica della Qualità v1.0 (23/11/2026), tabella «Chi può creare cosa»:

- assegnazione di mansione: il responsabile della persona, HR o Direzione; approva RDD;
- sospensione e rimozione: il responsabile o MSO; approva RDD; motivazione obbligatoria;
- acquisizione di competenza: il responsabile, HR o MSO; approva MSO.

Nessuno approva la propria richiesta. Chi ha un ruolo si riconosce dalla sigla del ruolo
nel catalogo (``SIGLA_APPROVA``): gli utenti di ogni passo sono un punto aperto della
specifica, qui stanno in un posto solo.

All'approvazione:

- assegnazione: se la persona non ha ancora la mansione entra in skill matrix a livello I
  (in formazione); il livello chiesto arriva solo con la sessione formativa chiusa;
- sospensione e rimozione: la skill matrix si aggiorna subito e la richiesta è evasa;
- competenza: resta approvata in attesa della sessione formativa.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

from django.db import transaction
from django.db.models import Q, prefetch_related_objects
from django.utils import timezone

from ..models import (
    AbilitazioneMacchina,
    AbilitazioneMacchinaStorico,
    CompetenzaCatalogo,
    CompetenzaSkm,
    DipendenteRuoloOperativo,
    LivelloSkm,
    ordinale_livello,
)
from ..models_skillmatrix import SkillMatrixConfig, ore_testo
from ..models_richieste import ContatoreRichieste, RichiestaCompetenze, RichiestaEvento, RichiestaPartecipante
from . import competenze_catalogo, struttura_vista
from . import mansionario_competenze as mc
from . import mansionario_struttura as mstr

R = RichiestaCompetenze
SIGLA_MANSIONI, SIGLA_COMPETENZE = "RDD", "MSO"
SIGLA_APPROVA = {R.TIPO_AGGIUNTA: SIGLA_MANSIONI, R.TIPO_SOSPENSIONE: SIGLA_MANSIONI, R.TIPO_RIMOZIONE: SIGLA_MANSIONI,
                 R.TIPO_COMPETENZA: SIGLA_COMPETENZE, R.TIPO_LINEA: SIGLA_MANSIONI}
# La linea di partenza non è una richiesta di qualcuno: il suo fascicolo (LP) regge la sessione e non entra negli elenchi.
PREFISSO = {R.TIPO_AGGIUNTA: "RAM", R.TIPO_SOSPENSIONE: "RAM", R.TIPO_RIMOZIONE: "RAM", R.TIPO_COMPETENZA: "RAC",
            R.TIPO_LINEA: "LP"}
LIVELLI = [c for c, _ in LivelloSkm.choices]
OBIETTIVI = [c for c in LIVELLI if c != LivelloSkm.IN_FORMAZIONE]  # si chiede 1, 2 o 3: lo 0 non è un traguardo


class RichiestaNonValida(ValueError):
    """Errore da mostrare a chi sta compilando o decidendo la richiesta."""


# ═══════════════════════════════════════════════════════════════════════════
# Chi è chi
# ═══════════════════════════════════════════════════════════════════════════

def titolari(sigla: str) -> set[int]:
    """Persone che oggi ricoprono il ruolo con questa sigla."""
    oggi = timezone.localdate()
    return set(DipendenteRuoloOperativo.objects.filter(ruolo__sigla=sigla, ruolo__is_active=True)
               .filter(Q(data_fine__isnull=True) | Q(data_fine__gte=oggi))
               .values_list("legacy_anagrafica_id", flat=True))


@dataclass
class Attore:
    """Chi sta guardando o agendo: il suo team e i ruoli che contano per le richieste."""

    user: object
    legacy_id: int | None = None
    nome: str = ""
    team: set = field(default_factory=set)
    gestione: bool = False       # HR, Qualità, Direzione: amministrazione anagrafica o dati HR
    sigle: set = field(default_factory=set)
    mod040: bool = False         # approva il MOD.040: ruolo MSO o permesso «Formazione (approva MOD.040)»
    _capo_di: tuple | None = None

    @property
    def capo_di(self) -> tuple[set, set]:
        """(aree, reparti) di cui ha la «Responsabilità del reparto»: è il CAR che valuta le competenze di lì."""
        if self._capo_di is None:
            aree, reparti = set(), set()
            if self.legacy_id:
                for area, reparto in (AbilitazioneMacchina.objects
                                      .filter(legacy_anagrafica_id=self.legacy_id, in_lista=True,
                                              stato=AbilitazioneMacchina.STATO_ATTIVA, competenza__attiva=True)
                                      .filter(Q(competenza__responsabilita_area__isnull=False)
                                              | Q(competenza__responsabilita_reparto__isnull=False))
                                      .values_list("competenza__responsabilita_area_id", "competenza__responsabilita_reparto_id")):
                    aree |= {area} - {None}
                    reparti |= {reparto} - {None}
            self._capo_di = (aree, reparti)
        return self._capo_di

    def e_car(self, mansione) -> bool:
        aree, reparti = self.capo_di if mansione is not None and self.legacy_id else (set(), set())
        return bool(mansione and (mansione.area_id in aree or mansione.reparto_id in reparti))

    def ha(self, sigla: str) -> bool:
        return sigla in self.sigle

    @property
    def responsabile(self) -> bool:
        return bool(self.team)


def attore(request) -> Attore:
    from ..views import _can_approve_formazione, _current_legacy_anagrafica_id
    from ..views_mansionario import _puo_vedere
    from ..views_mio_team import membri_team

    io = _current_legacy_anagrafica_id(request)
    a = Attore(user=request.user, legacy_id=io, gestione=_puo_vedere(request))
    a.nome = (request.user.get_full_name() or request.user.get_username() or "").strip()
    if io:
        a.team = set(membri_team(io))
        a.nome = struttura_vista._nomi([io]).get(io) or a.nome
        a.sigle = {s for s in (SIGLA_MANSIONI, SIGLA_COMPETENZE) if io in titolari(s)}
    a.mod040 = a.ha(SIGLA_COMPETENZE) or _can_approve_formazione(request)
    return a


def in_forza() -> set[int]:
    from . import capo_team

    return set(capo_team.mappa_capi_in_cache())


# ═══════════════════════════════════════════════════════════════════════════
# Creare
# ═══════════════════════════════════════════════════════════════════════════

def tipi_ammessi(a: Attore, persona_id: int | None = None) -> list[str]:
    """I tipi di richiesta che questo attore può creare (per questa persona, se indicata)."""
    suo = persona_id is None or persona_id in a.team
    tipi = []
    if a.gestione or (a.responsabile and suo):
        tipi.append(R.TIPO_AGGIUNTA)
    if a.ha(SIGLA_COMPETENZE) or (a.responsabile and suo):
        tipi += [R.TIPO_SOSPENSIONE, R.TIPO_RIMOZIONE]
    if a.gestione or a.ha(SIGLA_COMPETENZE) or (a.responsabile and suo):
        tipi.append(R.TIPO_COMPETENZA)
    return tipi


def persone_ammesse(a: Attore) -> list[dict]:
    """Le persone per cui l'attore può aprire almeno un tipo di richiesta."""
    from core.naming import chiave_testo
    from core.persone_tendine import cessati_anagrafica_ids

    from .esterni import esterni_ids

    ids = set(in_forza()) if (a.gestione or a.ha(SIGLA_COMPETENZE)) else set(a.team)
    ids -= cessati_anagrafica_ids() | esterni_ids()  # tendina: rapporto in corso, niente collaboratori esterni
    nomi = struttura_vista._nomi(sorted(ids))
    righe = [{"id": i, "nome": nomi.get(i) or f"#{i}"} for i in ids]
    righe.sort(key=lambda p: chiave_testo(p["nome"]))
    return righe


def livello_successivo(livello: str) -> str:
    """Il primo livello da chiedere sopra quello di oggi (L → U → O); '' se è già il massimo."""
    sopra = [c for c in OBIETTIVI if ordinale_livello(c) > ordinale_livello(livello)]
    return sopra[0] if sopra else ""


def avvisi_persona(nome: str, persona_id: int, mansione, ab) -> list[dict]:
    """Che cosa dire prima di inviare: ha già la mansione, è al massimo, è sospesa, c'è una richiesta aperta."""
    avvisi = []
    livello = (ab.livello or "") if ab else ""
    if ab is not None and ab.stato == AbilitazioneMacchina.STATO_SOSPESA:
        avvisi.append({"chiave": "sospesa", "testo": f"{nome} ha questa mansione sospesa (livello {livello or '—'})."})
    elif ab is not None:
        if livello_successivo(livello):
            avvisi.append({"chiave": "ha_gia", "testo": f"{nome} ha già questa mansione a livello {livello or '—'}: "
                                                        f"un'assegnazione serve solo per un livello più alto."})
        else:
            avvisi.append({"chiave": "massimo", "testo": f"{nome} ha già questa mansione al livello massimo ({livello}): "
                                                         f"non c'è un livello più alto da chiedere."})
    aperta = (R.objects.filter(mansione=mansione, stato__in=R.STATI_APERTI)
              .filter(Q(legacy_anagrafica_id=persona_id) | Q(partecipanti__legacy_anagrafica_id=persona_id)).first())
    if aperta is not None:
        avvisi.append({"chiave": "aperta", "testo": f"C'è già una richiesta aperta su questa mansione: {aperta.codice} "
                                                    f"({aperta.get_tipo_display().lower()}, {aperta.get_stato_display().lower()}).",
                       "richiesta": aperta})
    return avvisi


def _avvisi_del_gruppo(avvisi: list[dict], obiettivo: str) -> list[dict]:
    """In un gruppo il livello di ognuno è già in tabella: si avvisa solo per chi è già all'obiettivo,
    e una richiesta aperta che comprende più persone si dice una volta."""
    out, richieste = [], set()
    for x in avvisi:
        if x["chiave"] in ("ha_gia", "massimo") and ordinale_livello(x["livello"]) < ordinale_livello(obiettivo):
            continue
        if x["chiave"] == "aperta":
            if x["richiesta"].pk in richieste:
                continue
            richieste.add(x["richiesta"].pk)
        out.append(x)
    return out


def situazione(a: Attore, persone, *, mansione_id=None, competenze_ids=(), livello: str = "") -> dict | None:
    """Il pannello «Che cosa manca» della nuova richiesta, per una persona o per un gruppo.

    Avvisi prima di inviare (ha già la mansione, è al massimo, c'è una richiesta aperta) e la tabella
    competenze × persone: le celle da formare sono le righe della sessione che si aprirà. Solo le persone
    per cui chi guarda può chiedere; per una persona sola anche le mansioni che ha.
    """
    ammesse = {p["id"]: p["nome"] for p in persone_ammesse(a)}
    persone = [p for p in dict.fromkeys(persone) if p in ammesse]
    if not persone:
        return None
    out = {"persone": [{"id": p, "nome": ammesse[p]} for p in persone], "sola": persone[0] if len(persone) == 1 else None,
           "mansioni": [], "mansione": None, "competenze": [], "avvisi": [], "livello": livello, "proposto": "", "tabella": [],
           "da_formare": 0, "livelli_oggi": []}
    if out["sola"]:
        out["mansioni"] = [{
            "id": r["mansione"].pk, "nome": r["mansione"].nome, "livello": r["abilitazione"].livello or "",
            "sospesa": r["abilitazione"].stato == AbilitazioneMacchina.STATO_SOSPESA,
            "esito": r["valutazione"].esito_label, "esito_chiave": r["valutazione"].esito,
        } for r in mc.scheda_persona(persone[0])["righe"]]
    if competenze_ids:
        competenze = _competenze(competenze_ids)
        if competenze:
            out["competenze"] = competenze
            oggi = competenze_catalogo.livelli_persone(persone)
            out["proposto"] = livello_successivo(min((oggi.get((p, c.pk), "") for p in persone for c in competenze),
                                                      key=ordinale_livello))
            out["livello"] = livello if livello in OBIETTIVI else out["proposto"] or LivelloSkm.AUTONOMO.value
            out["tabella"] = che_cosa_manca(persone, competenze=competenze, livello=out["livello"])
    elif mansione_id:
        mansione = CompetenzaSkm.objects.filter(pk=mansione_id, tipo__in=mstr.TIPI_MANSIONE, attiva=True).first()
        if mansione is not None:
            out["mansione"] = mansione
            livelli = []
            for p in persone:
                ab = abilitazione(mansione, p)
                livelli.append((ab.livello or "") if ab else "")
                sospesa = ab is not None and ab.stato == AbilitazioneMacchina.STATO_SOSPESA
                out["livelli_oggi"].append({"id": p, "livello": livelli[-1], "ha": ab is not None, "sospesa": sospesa})
                out["avvisi"] += [{**x, "persona": p, "livello": livelli[-1], "sospesa": sospesa}
                                  for x in avvisi_persona(ammesse[p], p, mansione, ab)]
            if not any(x["sospesa"] for x in out["livelli_oggi"]):
                out["proposto"] = livello_successivo(min(livelli, key=ordinale_livello))
            out["livello"] = livello if livello in OBIETTIVI else out["proposto"] or LivelloSkm.AUTONOMO.value
            out["avvisi"] = _avvisi_del_gruppo(out["avvisi"], out["livello"]) if len(persone) > 1 else out["avvisi"]
            out["tabella"] = che_cosa_manca(persone, mansione=mansione, livello=out["livello"])
            # Finché vale la regola di prima ogni competenza ha il suo livello: allora la tabella lo mostra.
            out["serve_diverso"] = any(r["livello"] != out["livello"] for r in out["tabella"])
    _percorso_previsto(out)
    return out


def _competenze(ids) -> list[CompetenzaCatalogo]:
    """Le competenze attive scelte, nell'ordine in cui sono state scelte."""
    ids = list(dict.fromkeys(int(i) for i in ids if i))
    per_id = CompetenzaCatalogo.objects.filter(attiva=True).in_bulk(ids)
    return [per_id[i] for i in ids if i in per_id]


def _percorso_previsto(out: dict) -> None:
    """Percorso, ore e fine prevista delle competenze da colmare; corso che manca ed edizione già iscritta."""
    from . import sessioni as _sessioni

    ore, giorni = 0, 0
    for riga in out["tabella"]:
        voce = riga["voce"]
        for c in riga["celle"]:
            if not c["manca"]:
                continue
            out["da_formare"] += 1
            if voce is not None:
                ore += voce.ore_previste or 0
                giorni = max(giorni, voce.giorni_previsti or 0)
                riga["percorso"] = voce.percorso
            if c["corso_manca"]:
                i = _sessioni.iscrizione_proposta(c["persona"], voce.corso_id)
                c["iscrizione"] = i
                c["da_iscrivere"] = i is None or i.stato not in ("ISCRITTO", "IN_CORSO")
    out["ore_previste"] = ore_testo(ore) if ore else ""
    out["fine_prevista"] = timezone.localdate() + timedelta(days=giorni) if giorni else None


def abilitazione(mansione: CompetenzaSkm, legacy_id: int) -> AbilitazioneMacchina | None:
    """La riga di skill matrix della persona sulla mansione, se è in lista."""
    chiave = {"asset_id": mansione.asset_id} if mansione.asset_id else {"competenza": mansione}
    return AbilitazioneMacchina.objects.filter(legacy_anagrafica_id=legacy_id, in_lista=True, **chiave).first()


def aperte_su_mansioni(persone, mansioni) -> dict[tuple[int, int], R]:
    """``{(persona, mansione): richiesta}`` delle assegnazioni ancora aperte, anche se chieste per un gruppo."""
    persone = {int(p) for p in persone if p}
    out: dict[tuple[int, int], R] = {}
    if not persone:
        return out
    for r in (R.objects.filter(tipo=R.TIPO_AGGIUNTA, stato__in=R.STATI_APERTI, mansione__in=list(mansioni))
              .prefetch_related("partecipanti").order_by("pk")):
        for pid in persone & set(r.persone_ids):
            out[(pid, r.mansione_id)] = r
    return out


def url_nuova(**campi) -> str:
    """La pagina «Nuova richiesta» già compilata; i campi vuoti non entrano nell'indirizzo."""
    from urllib.parse import urlencode

    from django.urls import reverse

    return f"{reverse('anagrafica:richiesta_nuova')}?{urlencode({k: v for k, v in campi.items() if v})}"


def _nuovo_codice(tipo: str) -> str:
    anno = timezone.localdate().year
    prefisso = PREFISSO[tipo]
    ContatoreRichieste.objects.get_or_create(prefisso=prefisso, anno=anno)
    contatore = ContatoreRichieste.objects.select_for_update().get(prefisso=prefisso, anno=anno)
    contatore.ultimo += 1
    contatore.save(update_fields=["ultimo"])
    return f"{prefisso}-{anno}-{contatore.ultimo:04d}"


def _evento(richiesta: R, a: Attore, azione: str, *, prima: str = "", dopo: str = "", nota: str = "") -> None:
    RichiestaEvento.objects.create(richiesta=richiesta, utente=a.user, utente_nome=a.nome[:160], azione=azione,
                                   prima=prima[:160], dopo=dopo[:160], nota=nota)


@transaction.atomic
def _non_ha_gia(mansione, persona_id: int, livello: str, *, nome: bool = False) -> None:
    """Un'assegnazione non si chiede per chi ha già la mansione attiva a quel livello o sopra."""
    ab = abilitazione(mansione, persona_id)
    if ab is not None and ab.stato == AbilitazioneMacchina.STATO_ATTIVA \
            and ordinale_livello(ab.livello) >= ordinale_livello(livello):
        chi = (struttura_vista._nomi([persona_id]).get(persona_id) or f"#{persona_id}") if nome else "La persona"
        raise RichiestaNonValida(f"{chi} ha già la mansione a livello {ab.livello}.")


def crea(a: Attore, *, tipo: str, persona_id: int, mansione_id=None, competenza_id=None, livello: str = "",
         motivazione: str = "", altre_persone=(), altre_competenze=(), onboarding: bool = False, inquadramento: str = "") -> R:
    motivazione = (motivazione or "").strip()
    livello = (livello or "").strip().upper()
    if tipo not in dict(R.TIPO_CHOICES):
        raise RichiestaNonValida("Scegli il tipo di richiesta.")
    if not persona_id or persona_id not in in_forza():
        raise RichiestaNonValida("Scegli la persona.")
    if tipo not in tipi_ammessi(a, persona_id):
        raise RichiestaNonValida("Non puoi aprire questo tipo di richiesta per questa persona.")

    mansione = competenza = None
    competenze: list[CompetenzaCatalogo] = []
    if tipo in R.TIPI_MANSIONE:
        mansione = CompetenzaSkm.objects.filter(pk=mansione_id, tipo__in=mstr.TIPI_MANSIONE, attiva=True).first()
        if mansione is None:
            raise RichiestaNonValida("Scegli la mansione.")
        ab = abilitazione(mansione, persona_id)
        if tipo == R.TIPO_AGGIUNTA:
            if livello not in OBIETTIVI:
                raise RichiestaNonValida("Scegli il livello da raggiungere: L, U o O.")
            _non_ha_gia(mansione, persona_id, livello)
        else:
            livello = ""
            if ab is None:
                raise RichiestaNonValida("La persona non ha questa mansione.")
            if tipo == R.TIPO_SOSPENSIONE and ab.stato == AbilitazioneMacchina.STATO_SOSPESA:
                raise RichiestaNonValida("La mansione è già sospesa.")
            if not motivazione:
                raise RichiestaNonValida("Per sospendere o rimuovere una mansione serve la motivazione.")
    else:
        chieste = {int(i) for i in (competenza_id, *altre_competenze) if i}
        competenze = _competenze([competenza_id, *altre_competenze])
        if not competenze:
            raise RichiestaNonValida("Scegli almeno una competenza.")
        if len(competenze) != len(chieste):
            raise RichiestaNonValida("Una delle competenze scelte non c'è più: ricontrolla l'elenco.")
        competenza = competenze[0]
        if livello not in OBIETTIVI:
            raise RichiestaNonValida("Scegli il livello da raggiungere: 1, 2 o 3.")

    altre = []
    if onboarding:
        if tipo != R.TIPO_AGGIUNTA or not a.gestione:
            raise RichiestaNonValida("La formazione in ingresso la chiede HR, con una richiesta di assegnazione.")
        if inquadramento not in dict(R.INQUADRAMENTO_CHOICES):
            raise RichiestaNonValida("Per la formazione in ingresso scegli l'inquadramento: decide il prefisso della matricola.")
    else:
        inquadramento = ""
    for pid in dict.fromkeys(int(x) for x in (altre_persone or ()) if x):
        if pid == persona_id:
            continue
        if tipo not in R.TIPI_DI_GRUPPO:
            raise RichiestaNonValida("Più persone insieme solo per un'assegnazione di mansione o per le competenze.")
        if onboarding:
            raise RichiestaNonValida("La formazione in ingresso si chiede per una persona alla volta: ognuno ha la sua matricola.")
        if pid not in in_forza() or tipo not in tipi_ammessi(a, pid):
            raise RichiestaNonValida("Una delle altre persone non è tra quelle per cui puoi chiedere.")
        if tipo == R.TIPO_AGGIUNTA:
            _non_ha_gia(mansione, pid, livello, nome=True)
        altre.append(pid)

    for pid in [persona_id, *altre]:
        oggetto = Q(competenza__in=competenze) | Q(altre_competenze__in=competenze) if competenze else Q(mansione=mansione)
        doppia = (R.objects.filter(oggetto, tipo=tipo, stato__in=R.STATI_APERTI)
                  .filter(Q(legacy_anagrafica_id=pid) | Q(partecipanti__legacy_anagrafica_id=pid)).first())
        if doppia is not None:
            nome = struttura_vista._nomi([pid]).get(pid) or f"#{pid}"
            quale = ""
            if len(competenze) > 1:
                gia = {c.pk for c in doppia.competenze}
                quale = " su " + ", ".join(f"«{c.nome}»" for c in competenze if c.pk in gia)
            raise RichiestaNonValida(f"C'è già una richiesta aperta uguale per {nome}{quale}: {doppia.codice}.")

    richiesta = R.objects.create(
        codice=_nuovo_codice(tipo), tipo=tipo, legacy_anagrafica_id=persona_id, mansione=mansione,
        competenza=competenza, livello=livello, motivazione=motivazione, richiedente=a.user,
        onboarding=bool(onboarding), inquadramento=inquadramento,
        richiedente_legacy_id=a.legacy_id, richiedente_nome=a.nome[:160],
    )
    richiesta.altre_competenze.set(competenze[1:])
    for pid in altre:
        RichiestaPartecipante.objects.create(richiesta=richiesta, legacy_anagrafica_id=pid)
    nota = motivazione + (f"\nPersone: {1 + len(altre)}." if altre else "")
    _evento(richiesta, a, "Richiesta creata", dopo=richiesta.get_stato_display(), nota=nota.strip())
    return richiesta


# ═══════════════════════════════════════════════════════════════════════════
# Decidere
# ═══════════════════════════════════════════════════════════════════════════

def sigla_approva(richiesta: R) -> str:
    return SIGLA_APPROVA[richiesta.tipo]


def motivo_non_decide(a: Attore, richiesta: R) -> str:
    """Perché questo attore non può approvare o respingere; '' se può."""
    if richiesta.stato != R.STATO_IN_APPROVAZIONE:
        return "La richiesta non è più in approvazione."
    sigla = sigla_approva(richiesta)
    if not a.ha(sigla):
        return f"Approva chi ha il ruolo {sigla}."
    if richiesta.richiedente_id == a.user.pk or (a.legacy_id and richiesta.richiedente_legacy_id == a.legacy_id):
        return "Nessuno approva la propria richiesta: serve un altro titolare del ruolo."
    return ""


def _applica(richiesta: R, a: Attore) -> None:
    """Effetto dell'approvazione sulla skill matrix."""
    if richiesta.tipo == R.TIPO_COMPETENZA:
        return
    if richiesta.tipo == R.TIPO_AGGIUNTA:
        persone = richiesta.persone_ids
        nomi = struttura_vista._nomi(persone) if len(persone) > 1 else {}
        for pid in persone:  # una richiesta di gruppo mette in formazione ogni persona
            if abilitazione(richiesta.mansione, pid) is None:
                mstr.assegna(richiesta.mansione, legacy_anagrafica_id=pid, livello=LivelloSkm.IN_FORMAZIONE, user=a.user)
                _evento(richiesta, a, "Skill matrix: mansione in formazione", prima="non assegnata", dopo="I",
                        nota=nomi.get(pid, ""))
        return
    ab = abilitazione(richiesta.mansione, richiesta.legacy_anagrafica_id)
    if ab is None:
        raise RichiestaNonValida("La persona non ha più questa mansione: la richiesta va respinta.")
    oggi = timezone.localdate()
    if richiesta.tipo == R.TIPO_SOSPENSIONE:
        prima = ab.get_stato_display()
        ab.stato = AbilitazioneMacchina.STATO_SOSPESA
        ab.save(update_fields=["stato", "updated_at"])
        AbilitazioneMacchinaStorico.objects.create(
            legacy_anagrafica_id=ab.legacy_anagrafica_id, asset_id=ab.asset_id, competenza_id=ab.competenza_id,
            livello=ab.livello, data_rilevazione=oggi, fonte=AbilitazioneMacchinaStorico.FONTE_MANUALE,
            note=f"Sospesa con richiesta {richiesta.codice}"[:255],
        )
        _evento(richiesta, a, "Skill matrix: mansione sospesa", prima=prima, dopo="Sospesa")
    else:
        prima = f"livello {ab.livello or '—'}"
        mstr.togli(ab)
        _evento(richiesta, a, "Skill matrix: mansione rimossa", prima=prima, dopo="rimossa")


@transaction.atomic
def decidi(a: Attore, richiesta: R, *, approva: bool, nota: str = "") -> R:
    richiesta = R.objects.select_for_update().get(pk=richiesta.pk)
    motivo = motivo_non_decide(a, richiesta)
    if motivo:
        raise RichiestaNonValida(motivo)
    nota = (nota or "").strip()
    if not approva and not nota:
        raise RichiestaNonValida("Per respingere scrivi il motivo.")
    prima = richiesta.get_stato_display()
    adesso = timezone.now()
    richiesta.deciso_da, richiesta.deciso_da_nome = a.user, a.nome[:160]
    richiesta.decisa_il, richiesta.nota_decisione = adesso, nota
    if approva:
        richiesta.stato = R.STATO_APPROVATA
        _applica(richiesta, a)
        if richiesta.senza_sessione:
            richiesta.stato, richiesta.evasa_il = R.STATO_EVASA, adesso
    else:
        richiesta.stato = R.STATO_RESPINTA
    richiesta.save()
    _evento(richiesta, a, "Richiesta approvata" if approva else "Richiesta respinta", prima=prima,
            dopo=richiesta.get_stato_display(), nota=nota)
    return richiesta


# ═══════════════════════════════════════════════════════════════════════════
# Vedere
# ═══════════════════════════════════════════════════════════════════════════

def puo_vedere(a: Attore, richiesta: R) -> bool:
    persone = set(richiesta.persone_ids)
    return bool(a.gestione or a.ha(sigla_approva(richiesta)) or richiesta.richiedente_id == a.user.pk
                or persone & set(a.team) or (a.legacy_id and a.legacy_id in persone))


def visibili(a: Attore, *, con_linea: bool = False):
    qs = R.objects.select_related("mansione", "competenza")
    if not con_linea:
        qs = qs.exclude(tipo=R.TIPO_LINEA)
    if a.gestione:
        return qs
    filtro = Q(richiedente=a.user)
    if a.team:
        filtro |= Q(legacy_anagrafica_id__in=a.team) | Q(partecipanti__legacy_anagrafica_id__in=a.team)
    if a.legacy_id:
        filtro |= Q(legacy_anagrafica_id=a.legacy_id) | Q(partecipanti__legacy_anagrafica_id=a.legacy_id)
    tipi = [t for t, s in SIGLA_APPROVA.items() if a.ha(s)]
    if tipi:
        filtro |= Q(tipo__in=tipi)
    return qs.filter(pk__in=R.objects.filter(filtro).values("pk"))


def tocca_a(richiesta: R) -> str:
    """A chi tocca il prossimo passo, in parole."""
    if richiesta.stato == R.STATO_IN_APPROVAZIONE:
        return f"{sigla_approva(richiesta)}: approvare"
    if richiesta.stato == R.STATO_APPROVATA:
        from ..models_sessioni import SessioneFormativa

        sessione = SessioneFormativa.objects.filter(richiesta=richiesta).first()
        if sessione is not None:
            from . import sessioni

            return sessioni.tocca_a(sessione) or ""
        return "Qualità o HR: aprire la sessione formativa"
    return ""


def righe(richieste) -> list[dict]:
    """Le richieste con nome della persona e prossimo passo, pronte per un elenco."""
    richieste = list(richieste)
    prefetch_related_objects([r for r in richieste if r.competenza_id], "altre_competenze")
    nomi = struttura_vista._nomi(sorted({r.legacy_anagrafica_id for r in richieste}))
    oggi = timezone.localdate()
    out = []
    for r in richieste:
        persona = nomi.get(r.legacy_anagrafica_id) or f"#{r.legacy_anagrafica_id}"
        altri = len(r.persone_ids) - 1
        if altri > 0:
            persona += f" e altre {altri}" if altri > 1 else " e un'altra persona"
        out.append({"richiesta": r, "persona": persona, "tocca_a": tocca_a(r),
                    "giorni": (oggi - timezone.localtime(r.creata_il).date()).days})
    return out


def da_fare(a: Attore) -> dict:
    """Che cosa aspetta questo attore e che cosa, di suo, aspetta gli altri."""
    tipi = [t for t, s in SIGLA_APPROVA.items() if a.ha(s)]
    da_approvare = []
    if tipi:
        qs = R.objects.select_related("mansione", "competenza").filter(stato=R.STATO_IN_APPROVAZIONE, tipo__in=tipi)
        da_approvare = [r for r in qs.order_by("creata_il") if not motivo_non_decide(a, r)]
    in_attesa = (R.objects.select_related("mansione", "competenza")
                 .filter(richiedente=a.user, stato__in=R.STATI_APERTI).exclude(tipo=R.TIPO_LINEA).order_by("creata_il"))
    return {"da_approvare": righe(da_approvare), "in_attesa": righe(in_attesa)}


def conta_da_fare(a: Attore) -> int:
    return len(da_fare(a)["da_approvare"])


def che_cosa_manca(persone, *, mansione=None, competenze=(), livello: str = "") -> list[dict]:
    """Competenze × persone con il livello di oggi, quello che serve e chi va formato.

    È la stessa tabella della nuova richiesta, del dettaglio e della sessione che si apre
    all'approvazione: la sessione ha una riga per ogni cella «da formare». Senza il requisito formale
    (corso, qualifica, processo qualificato) la competenza vale 0, quindi è da formare.
    """
    from .esplora_semplice import livello_competenza as lv

    persone = list(dict.fromkeys(persone))
    config = SkillMatrixConfig.get_instance()
    voci = list(mc.competenze(mansione)) if mansione is not None else []
    req = mc.Requisiti(persone, voci)
    if mansione is None:
        righe_ = [(None, c.pk, c.nome, livello) for c in competenze]
        if righe_:
            req.livelli = competenze_catalogo.livelli_persone(persone)
    else:
        righe_ = [(v, v.catalogo_id, v.nome, mc.richiesto(v, config, livello)) for v in voci]
    out = []
    for voce, catalogo_id, nome, serve in righe_:
        celle = []
        for pid in persone:
            oggi = req.livelli.get((pid, catalogo_id), "")
            requisito = req.mancante(voce, pid) if voce is not None else ""
            if requisito and oggi:
                oggi = LivelloSkm.IN_FORMAZIONE.value
            manca = bool(requisito) or ordinale_livello(oggi) < ordinale_livello(serve)
            corso = bool(requisito and voce.corso_id) and (pid, voce.corso_id) not in req.corsi_ok
            celle.append({"persona": pid, "livello": oggi, "oggi": lv(oggi), "manca": manca, "requisito": requisito,
                          "corso_manca": voce.corso if corso else None})
        out.append({"voce": voce, "catalogo_id": catalogo_id, "nome": nome, "livello": serve, "richiesto": lv(serve), "celle": celle})
    return out


def fabbisogno(richiesta: R) -> list[dict]:
    if richiesta.senza_sessione or richiesta.tipo == R.TIPO_LINEA:
        return []
    return che_cosa_manca(richiesta.persone_ids, mansione=richiesta.mansione, competenze=richiesta.competenze,
                          livello=richiesta.livello)


def da_formare(tabella) -> int:
    return sum(1 for riga in tabella for c in riga["celle"] if c["manca"])


def passi(richiesta: R) -> list[dict]:
    """La fila dei passi con quello corrente, per la testata della richiesta."""
    sigla = sigla_approva(richiesta)
    firma = "RDD, poi la persona" if richiesta.su_mansione else "MSO, poi la persona"
    if richiesta.senza_sessione:
        nomi = [("Richiesta", richiesta.richiedente_nome), ("Approvazione", f"Tocca a {sigla}"),
                ("Skill matrix aggiornata", "Senza sessione formativa")]
        corrente = {R.STATO_IN_APPROVAZIONE: 1, R.STATO_RESPINTA: 1}.get(richiesta.stato, 3)
    else:
        nomi = [("Richiesta", richiesta.richiedente_nome), ("Approvazione", f"Tocca a {sigla}"),
                ("Formazione", "Sessione aperta da sola"), ("Firme di chiusura", firma),
                ("Chiusa", "Livello nella skill matrix")]
        corrente = {R.STATO_IN_APPROVAZIONE: 1, R.STATO_RESPINTA: 1, R.STATO_APPROVATA: 2}.get(richiesta.stato, 5)
    out = []
    for i, (nome, sotto) in enumerate(nomi):
        stato = "fatto" if i < corrente else "ora" if i == corrente else ""
        if i == 1 and richiesta.stato == R.STATO_RESPINTA:
            stato, sotto = "respinta", f"Respinta da {richiesta.deciso_da_nome}"
        elif i == 1 and richiesta.decisa_il:
            sotto = f"{richiesta.deciso_da_nome}, {timezone.localtime(richiesta.decisa_il):%d/%m/%Y}"
        elif i == 0:
            sotto = f"{sotto}, {timezone.localtime(richiesta.creata_il):%d/%m/%Y}"
        out.append({"nome": nome, "sotto": sotto, "stato": stato})
    return out
