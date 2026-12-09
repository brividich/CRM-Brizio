"""Guida dinamica di KICK-OFF: «KICK-OFF: il quadro», «Le mie attività» e «Da gestire».

Solo conteggi, con le stesse query e gli stessi permessi delle viste (``scoped_tasks_queryset``,
``scoped_projects_queryset``, ``has_task_permission``, ``build_da_gestire_per_commessa``,
``richieste_da_decidere``): mai titoli, descrizioni, nomi di commesse, clienti o persone.
"""
from __future__ import annotations

from django.urls import reverse

from core.guida_dinamica import Comando, Pagina, Passo, Spiegazione

MODULO = "KICK-OFF"
CHI_CREA = "chi gestisce KICK-OFF (permesso «creare» sulle attività KICK-OFF)"
CHI_CAPOCOMMESSA = "il capocommessa della commessa (chi ha pieni poteri sulla commessa)"


def _puo(codice: str):
    def controllo(request) -> bool:
        from .access import has_task_permission

        return bool(has_task_permission(request, codice))

    return controllo


_vede = _puo("tasks_view")
_crea = _puo("tasks_create")
_amministra = _puo("tasks_admin")


def _plurale(n: int, uno: str, molti: str) -> str:
    return f"{n} {uno if n == 1 else molti}"


def _etichetta_stato(valore: str) -> str:
    """Etichetta della tendina «Stato» nelle righe delle attività (``services.elenco.STATI_ATTIVITA``)."""
    from .services.elenco import STATI_ATTIVITA

    return next((etichetta for v, etichetta, _verbo in STATI_ATTIVITA if v == valore), "")


def _soglie_prontezza() -> tuple[int, int, int]:
    """(criteri per «Pronto», criteri per «Quasi pronto», criteri totali) dal calcolo di ``readiness``."""
    from .readiness import _level_for

    totale = 4
    pronto = min(n for n in range(totale + 1) if _level_for(n) == "ready")
    quasi = min(n for n in range(totale + 1) if _level_for(n) == "partial")
    return pronto, quasi, totale


def _spiegazioni_stati() -> list[Spiegazione]:
    from .models import TaskStatus as S

    return [
        Spiegazione(S.TODO.label, "Attività del piano non ancora iniziata."),
        Spiegazione(S.IN_PROGRESS.label, "Qualcuno ci sta lavorando."),
        Spiegazione(S.DONE.label, "Attività finita: non conta più fra le aperte né fra le scadute."),
        Spiegazione(S.CANCELED.label, "Attività che non serve più: la può scegliere solo chi ha i pieni poteri "
                    "sulla commessa."),
    ]


def _spiegazione_scadute() -> Spiegazione:
    from .models import TaskStatus
    from .views._shared import OPEN_STATUSES

    aperte = ", ".join(TaskStatus(s).label for s in (TaskStatus.TODO, TaskStatus.IN_PROGRESS) if s in OPEN_STATUSES)
    return Spiegazione("Scadute", "Voci con la data di fine già passata e ancora aperte.",
                       f"contano solo le voci negli stati {aperte}")


# ── KICK-OFF: il quadro ─────────────────────────────────────────────────────

class PaginaQuadro(Pagina):
    rotte = ("tasks:list",)
    modulo = MODULO
    titolo = "KICK-OFF: il quadro"

    def puo_vedere(self, request, kwargs):
        return _vede(request)

    def _dati(self, request) -> dict:
        from django.db.models import Count
        from django.utils import timezone

        from .access import has_task_permission, scoped_tasks_queryset
        from .models import TaskStatus
        from .views._shared import OPEN_STATUSES

        # Stesso perimetro delle tessere in alto di ``task_list`` (senza il filtro di una commessa).
        stats_qs = scoped_tasks_queryset(request).order_by()
        per_stato = {r["status"]: r["n"] for r in stats_qs.values("status").annotate(n=Count("id")).order_by()}
        dati = {
            "totale": stats_qs.count(),
            "per_stato": {s: int(per_stato.get(s, 0)) for s in TaskStatus.values},
            "scadute": stats_qs.filter(due_date__lt=timezone.localdate(), status__in=OPEN_STATUSES).count(),
            "admin": has_task_permission(request, "tasks_admin"),
        }
        if dati["admin"]:
            dati["non_assegnate"] = stats_qs.filter(assigned_to__isnull=True).count()
            dati["senza_data"] = stats_qs.filter(due_date__isnull=True).count()
        return dati

    def stato(self, request, kwargs):
        from .models import TaskStatus as S

        d = self._dati(request)
        if not d["totale"]:
            return ["Nel tuo perimetro non ci sono attività KICK-OFF."]
        ps = d["per_stato"]
        righe = [
            f"Attività nel tuo perimetro: {d['totale']} ({S.TODO.label}: {ps[S.TODO]}, {S.IN_PROGRESS.label}: "
            f"{ps[S.IN_PROGRESS]}, Completate: {ps[S.DONE]}, Annullate: {ps[S.CANCELED]}).",
            f"Scadute e ancora aperte: {d['scadute']}.",
        ]
        if d["admin"]:
            righe.append(f"Non assegnate: {d['non_assegnate']}. Senza data fine: {d['senza_data']}.")
        return righe

    def passi(self, request, kwargs):
        d = self._dati(request)
        base = reverse("tasks:list")
        passi = []
        if d["scadute"]:
            passi.append(Passo(
                testo=_plurale(d["scadute"], "attività è scaduta e ancora aperta",
                               "attività sono scadute e ancora aperte") + ".",
                aiuto="La tessera «Scadute» apre l'elenco filtrato: sposta la data o chiudi l'attività dalla riga.",
                livello="danger", pulsante="Scadute", azione="url", bersaglio=f"{base}?mine=0&overdue=on",
            ))
        if d["admin"] and (d["non_assegnate"] or d["senza_data"]):
            passi.append(Passo(
                testo=f"Attività senza responsabile: {d['non_assegnate']}; senza data fine: {d['senza_data']}.",
                aiuto="«Da gestire» le raccoglie per commessa, dalla più urgente.",
                livello="warn", pulsante="Vai a «Da gestire»", azione="url", bersaglio=reverse("tasks:da_gestire"),
            ))
        if not d["totale"] and _crea(request):
            passi.append(Passo(
                testo="Non ci sono ancora attività: si parte da un kickoff.",
                aiuto="Le attività si creano dentro la commessa, dopo il kickoff.",
                livello="info", pulsante="+ Nuovo kickoff", azione="url", bersaglio=reverse("tasks:project_create"),
            ))
        return passi

    def spiegazioni(self, request, kwargs):
        pronto, quasi, totale = _soglie_prontezza()
        return [
            *_spiegazioni_stati(),
            _spiegazione_scadute(),
            Spiegazione("Prontezza all'avvio", "Quanti dei criteri della commessa sono a posto: VRF, incontro "
                        "kickoff svolto, team (capocommessa e programmatore), piano attività con date.",
                        f"Pronto con {pronto} criteri su {totale}, Quasi pronto da {quasi}, sotto è Non pronto"),
        ]


# ── Le mie attività ─────────────────────────────────────────────────────────

class PaginaMieAttivita(Pagina):
    rotte = ("tasks:mie_azioni",)
    modulo = MODULO
    titolo = "Le mie attività"

    def puo_vedere(self, request, kwargs):
        return _vede(request)

    def _aperte(self, request) -> dict[str, tuple[int, int]]:
        """Per tipo: (aperte, scadute), come ``mie_azioni`` con «Aperte»."""
        from django.utils import timezone

        from .access import scoped_projects_queryset, scoped_tasks_queryset
        from .models import (
            MeetingActionItem, MeetingActionStatus, MeetingIssue, MeetingIssueStatus, ProjectTechRef, TechRefStatus,
        )
        from .services.programmi import senza_attivita_aperta
        from .views.mie_azioni import KIND_ACTION, KIND_ISSUE, KIND_TASK, KIND_TECH, TASK_OPEN

        oggi = timezone.localdate()
        common = {"assigned_to": request.user, "project_id__in": scoped_projects_queryset(request).values("id")}
        insiemi = {
            KIND_TASK: scoped_tasks_queryset(request).filter(assigned_to=request.user, status__in=TASK_OPEN),
            KIND_ACTION: MeetingActionItem.objects.filter(status=MeetingActionStatus.OPEN, **common),
            KIND_ISSUE: MeetingIssue.objects.filter(status=MeetingIssueStatus.OPEN, **common),
            KIND_TECH: senza_attivita_aperta(ProjectTechRef.objects.filter(**common)).filter(status=TechRefStatus.OPEN),
        }
        return {k: (qs.order_by().count(), qs.order_by().filter(due_date__lt=oggi).count()) for k, qs in insiemi.items()}

    def _spostamenti(self, request) -> int:
        from .access import scoped_projects_queryset
        from .services.spostamenti import richieste_da_decidere

        return len(richieste_da_decidere(request, scoped_projects_queryset(request)))

    def stato(self, request, kwargs):
        from .views.mie_azioni import KIND_ACTION, KIND_ISSUE, KIND_TASK, KIND_TECH

        a = self._aperte(request)
        aperte = sum(n for n, _s in a.values())
        scadute = sum(s for _n, s in a.values())
        sposta = self._spostamenti(request)
        if not (aperte or sposta):
            return ["Non hai voci aperte assegnate a te."]
        righe = [
            f"Voci aperte assegnate a te: {aperte} (attività del piano: {a[KIND_TASK][0]}, attività d'incontro: "
            f"{a[KIND_ACTION][0]}, problemi: {a[KIND_ISSUE][0]}, programmi e FAI: {a[KIND_TECH][0]}).",
            f"Scadute: {scadute}.",
        ]
        if sposta:
            righe.append(f"Spostamenti da decidere: {sposta}.")
        return righe

    def passi(self, request, kwargs):
        from .models import TaskStatus
        from .views.mie_azioni import KIND_ACTION, KIND_ISSUE, KIND_TASK, KIND_TECH

        a = self._aperte(request)
        scadute = sum(s for _n, s in a.values())
        sposta = self._spostamenti(request)
        base = reverse("tasks:mie_azioni")
        completata = _etichetta_stato(TaskStatus.DONE)
        passi = []
        if scadute:
            # Il pulsante della prima riga scaduta: tendina «Stato» per il piano, «Fatta» o «Risolto» per le altre.
            if a[KIND_TASK][1]:
                pulsante = completata
            elif a[KIND_ACTION][1] or a[KIND_TECH][1]:
                pulsante = "Fatta"
            else:
                pulsante = "Risolto"
            passi.append(Passo(
                testo=f"Hai {_plurale(scadute, 'voce scaduta', 'voci scadute')}.",
                aiuto=f"Se è finita: sulle attività del piano scegli «{completata}» nella colonna Stato, su attività "
                      "d'incontro e programmi premi «Fatta», sui problemi «Risolto». Se serve più tempo cambia la "
                      "data: se non hai i pieni poteri parte una richiesta al capocommessa.",
                livello="danger", pulsante=pulsante, azione="url", bersaglio=f"{base}?stato=aperte&scadenza=scadute",
            ))
        if sposta:
            passi.append(Passo(
                testo=f"{_plurale(sposta, 'richiesta di spostamento aspetta', 'richieste di spostamento aspettano')} "
                      "la tua decisione.",
                aiuto="Approva, rifiuta o approva con date diverse: decide il primo capocommessa che risponde.",
                livello="warn", pulsante="Approva", azione="ancora", bersaglio="spostamenti",
            ))
        return passi

    def spiegazioni(self, request, kwargs):
        from .services.elenco import PER_PAGINA

        return [
            *_spiegazioni_stati(),
            _spiegazione_scadute(),
            Spiegazione("Attività d'incontro", "Impegno deciso in un incontro: chi fa cosa entro quando. Si chiude "
                        "con «Fatta»."),
            Spiegazione("Problema", "Problema emerso in un incontro e assegnato a te. Si chiude con «Risolto»."),
            Spiegazione("Programmi e FAI", "Programmi e FAI della commessa assegnati a te che non hanno già "
                        "un'attività del piano aperta."),
            Spiegazione("Spostamenti da decidere", "Richieste degli incaricati di cambiare le date di un'attività: "
                        "le vede e le decide chi ha i pieni poteri sulla commessa."),
            Spiegazione("Elenco", "Prima le voci aperte, poi per scadenza; quelle senza data in fondo.",
                        f"{PER_PAGINA} righe per pagina"),
        ]


# ── Da gestire ──────────────────────────────────────────────────────────────

class PaginaDaGestire(Pagina):
    rotte = ("tasks:da_gestire",)
    modulo = MODULO
    titolo = "Da gestire"

    def puo_vedere(self, request, kwargs):
        return _vede(request)

    def _dati(self, request) -> dict:
        from .access import has_task_permission
        from .da_gestire import build_da_gestire_per_commessa

        # Stesso ambito di partenza della vista: «Portfolio» per chi amministra, «Le mie» per gli altri.
        scope = "portfolio" if has_task_permission(request, "tasks_admin") else "mine"
        return build_da_gestire_per_commessa(request, scope)

    def stato(self, request, kwargs):
        from .da_gestire import _CHIP

        d = self._dati(request)
        righe = d["righe"]
        ambito = "Portfolio" if d["scope"] == "portfolio" else "Le mie"
        if not righe:
            return [f"Vista «{ambito}»: niente da gestire."]
        totali = [
            f"{n} {sing if n == 1 else plur}"
            for chiave, sing, plur, _tono in _CHIP
            if (n := sum(r["conteggi"].get(chiave, 0) for r in righe))
        ]
        non_pronte = sum(1 for r in righe if r["manca"])
        out = [f"Vista «{ambito}»: {_plurale(len(righe), 'commessa', 'commesse')} con qualcosa da gestire."]
        if totali:
            out.append("In tutto: " + ", ".join(totali) + ".")
        if non_pronte:
            out.append(f"Commesse non ancora pronte all'avvio: {non_pronte}.")
        return out

    def passi(self, request, kwargs):
        d = self._dati(request)
        righe = d["righe"]
        base = f"{reverse('tasks:da_gestire')}?scope={d['scope']}"
        passi = []
        urgenti = [i for i, r in enumerate(righe) if r["conteggi"].get("scadute") or r["conteggi"].get("problemi")]
        if urgenti:
            primo = urgenti[0]
            aperta = primo == 0     # la prima riga è già aperta
            passi.append(Passo(
                testo=f"{_plurale(len(urgenti), 'commessa ha', 'commesse hanno')} voci scadute o problemi aperti.",
                aiuto="Le commesse più urgenti sono in cima e la prima è già aperta: ogni voce porta alla sua "
                      "pagina." if aperta else "Apri la riga per vedere le voci: ognuna porta alla sua pagina.",
                livello="danger", pulsante="" if aperta else f"Vedi {righe[primo]['n']}",
                azione="" if aperta else "url", bersaglio="" if aperta else base,
            ))
        manca = next(((r, m) for r in righe for m in r["manca"] if m.get("url")), None)
        if manca:
            non_pronte = sum(1 for r in righe if r["manca"])
            _r, m = manca
            passi.append(Passo(
                testo=f"{_plurale(non_pronte, 'commessa non è pronta', 'commesse non sono pronte')} all'avvio.",
                aiuto="Ogni «Manca …» nella riga aperta porta dove si completa quel criterio.",
                livello="warn", pulsante=f"Manca {m['testo']}", azione="url", bersaglio=m["url"],
            ))
        return passi

    def spiegazioni(self, request, kwargs):
        from .da_gestire import _CHIP, _MANCA, _MAX_VOCI

        voci = {
            "scadute": "Attività del piano, attività d'incontro o problemi con la data già passata.",
            "problemi": "Problemi emersi negli incontri e non ancora risolti.",
            "non_assegnate": "Attività del piano aperte senza responsabile.",
            "senza_data": "Attività del piano aperte senza data di fine.",
            "ferme": "Attività in corso che nessuno aggiorna da tempo.",
        }
        pronto, _quasi, totale = _soglie_prontezza()
        return [
            *[Spiegazione(plur.capitalize(), voci[chiave]) for chiave, _sing, plur, _tono in _CHIP if chiave in voci],
            Spiegazione("Manca", "Criterio di prontezza all'avvio non ancora a posto: "
                        + ", ".join(_MANCA.values()) + ".", f"pronta con {pronto} criteri su {totale}"),
            Spiegazione("Portfolio", "Tutte le commesse che puoi vedere. È la vista di partenza per chi amministra "
                        "KICK-OFF."),
            Spiegazione("Le mie", "Solo le commesse che hai creato o in cui sei nel team, e le voci a tuo nome."),
            Spiegazione("Ordine delle righe", "Prima le commesse con più scadute e problemi, che pesano di più.",
                        f"fino a {_MAX_VOCI} voci per commessa"),
        ]


# ── Scenari sintetici per ``ai_eval --guida`` ───────────────────────────────

def _attivita_di_prova(request, *, giorni: int) -> None:
    from datetime import timedelta

    from django.utils import timezone

    from .models import Task, TaskStatus

    Task.objects.create(
        title="Prova guida dinamica", description="Attività di prova", status=TaskStatus.TODO,
        due_date=timezone.localdate() + timedelta(days=giorni),
        created_by=request.user, assigned_to=request.user,
    )


def _scenario_attivita_scaduta(request) -> dict:
    """Un'attività del piano assegnata a chi guarda, scaduta ieri."""
    _attivita_di_prova(request, giorni=-1)
    return {}


def _scenario_attivita_in_regola(request) -> dict:
    """Un'attività assegnata a chi guarda, con la scadenza fra un mese: niente da fare adesso."""
    _attivita_di_prova(request, giorni=30)
    return {}


SCENARI = {"attivita_scaduta": _scenario_attivita_scaduta, "attivita_in_regola": _scenario_attivita_in_regola}

PAGINE = [PaginaQuadro(), PaginaMieAttivita(), PaginaDaGestire()]

COMANDI = [
    Comando("kickoff nuovo nuova progetto avviare avvio creare aprire", "+ Nuovo kickoff",
            "KICK-OFF › Tutti i kickoff", "tasks:project_create", permesso=_crea, chi=CHI_CREA),
    Comando("kickoff spostamento spostamenti approvare approvo rifiutare rifiuto decidere richiesta", "Approva",
            "KICK-OFF › Le mie attività › Spostamenti da decidere", "tasks:mie_azioni",
            query="#spostamenti", permesso=_vede, chi=CHI_CAPOCOMMESSA),
    Comando("kickoff attività spostare sposto spostamento rinviare rinvio posticipare posticipo",
            "Chiedi", "KICK-OFF › Le mie attività › ⋯ › Chiedi lo spostamento", "tasks:mie_azioni", permesso=_vede),
    Comando("kickoff attività incontro azione azioni fatta fatte completare completata", "Fatta",
            "KICK-OFF › Le mie attività", "tasks:mie_azioni", permesso=_vede),
    Comando("kickoff problema problemi incontro risolto risolvere risolvo chiudere", "Risolto",
            "KICK-OFF › Le mie attività", "tasks:mie_azioni", query="?tipo=problema", permesso=_vede),
    Comando("kickoff incontri incontro riunione riunioni calendario convocazione", "Calendario incontri",
            "KICK-OFF › il quadro", "tasks:incontri_calendario", permesso=_vede),
    Comando("kickoff gestire scadute ferme responsabile", "Vai a «Da gestire»",
            "KICK-OFF › il quadro › Alert operativi", "tasks:da_gestire", permesso=_vede),
    Comando("fai first article inspection nuovo nuova scheda primo pezzo", "+ Nuovo FAI", "KICK-OFF › FAI",
            "tasks:fai_nuovo", permesso=_amministra, chi="chi amministra KICK-OFF"),
    Comando("kickoff importare import excel caricare file", "Import Excel", "KICK-OFF › Tutti i kickoff",
            "tasks:import_excel", permesso=_crea, chi=CHI_CREA),
]
