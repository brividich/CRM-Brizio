"""Refresh procedure: il percorso di rilettura delle procedure, separato dalla libreria CN-SGI.

Stesse tabelle di sempre (``ProcedureCampaign`` = un refresh, ``ProcedureAssignment`` = un documento
da rileggere per una persona): qui solo le regole di presentazione condivise dalle pagine del modulo.

- :func:`puo_gestire`: chi organizza i refresh. Chi gestisce CN-SGI li gestisce già; in più chi ha il
  permesso sulla pagina dei refresh (``/procedure-refresh/admin/campagne/``) anche senza gestire la libreria.
- :func:`stato`: lo stato in parole semplici (Da leggere / Iniziato / Letto / Scaduto / Annullato).
- :func:`percorsi_di`: i refresh di una persona come «corsi», con avanzamento e prossimo documento.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from django.utils import timezone

from .models import AssignmentStatus, CampaignStatus, ProcedureAssignment, scaduta_ora

PATH_GESTIONE = "/procedure-refresh/admin/campagne/"
GIORNI_URGENTE = 7

STATI = {
    "da_leggere": ("Da leggere", ""),
    "iniziato": ("Iniziato", "warn"),
    "letto": ("Letto", "ok"),
    "scaduto": ("Scaduto", "bad"),
    "annullato": ("Annullato", ""),
}


def puo_gestire(request) -> bool:
    from .views import _can_manage

    if _can_manage(request):
        return True
    try:
        from core.acl_v2 import check_acl_access_v2
        from core.legacy_utils import get_legacy_user

        return bool(check_acl_access_v2(
            path=PATH_GESTIONE, legacy_user=get_legacy_user(request.user), django_user=request.user, request=request,
        ))
    except Exception:
        return False


def stato(a, oggi=None) -> str:
    oggi = oggi or timezone.localdate()
    if a.status == AssignmentStatus.READ_CONFIRMED:
        return "letto"
    if a.status == AssignmentStatus.CANCELLED:
        return "annullato"
    if scaduta_ora(a, oggi):
        return "scaduto"
    if a.status == AssignmentStatus.OPENED or a.first_opened_at:
        return "iniziato"
    return "da_leggere"


def etichetta(codice: str) -> tuple[str, str]:
    return STATI.get(codice, (codice, ""))


@dataclass
class Riga:
    a: ProcedureAssignment
    stato: str

    @property
    def etichetta(self) -> str:
        return etichetta(self.stato)[0]

    @property
    def tono(self) -> str:
        return etichetta(self.stato)[1]


@dataclass
class Percorso:
    campagna: object
    righe: list = field(default_factory=list)
    scadenza: object = None
    giorni: int | None = None

    @property
    def totale(self) -> int:
        return len(self.righe)

    @property
    def fatti(self) -> int:
        return sum(1 for r in self.righe if r.stato == "letto")

    @property
    def pct(self) -> int:
        return round(100 * self.fatti / self.totale) if self.totale else 0

    @property
    def completato(self) -> bool:
        return bool(self.totale) and self.fatti == self.totale

    @property
    def prossima(self):
        """Il documento da cui ripartire: prima gli iniziati, poi i da leggere, in ordine di sessione."""
        for voluto in ("iniziato", "scaduto", "da_leggere"):
            for r in self.righe:
                if r.stato == voluto:
                    return r.a
        return None

    @property
    def iniziato(self) -> bool:
        return any(r.stato in ("iniziato", "letto") for r in self.righe)

    @property
    def tono(self) -> str:
        if self.completato:
            return "ok"
        if self.giorni is not None and self.giorni < 0:
            return "bad"
        if self.giorni is not None and self.giorni <= GIORNI_URGENTE:
            return "warn"
        return ""

    @property
    def quando(self) -> str:
        """«entro il 10/12 · fra 10 giorni» in parole."""
        if self.scadenza is None or self.giorni is None:
            return "senza scadenza"
        d = self.scadenza.strftime("%d/%m")
        if self.giorni < 0:
            n = -self.giorni
            return f"scaduto il {d} · da {n} giorn{'o' if n == 1 else 'i'}"
        if self.giorni == 0:
            return f"entro oggi ({d})"
        if self.giorni == 1:
            return f"entro domani ({d})"
        return f"entro il {d} · fra {self.giorni} giorni"

    @property
    def completato_il(self):
        date = [r.a.read_confirmed_at for r in self.righe if r.a.read_confirmed_at]
        return max(date) if date else None


def percorsi_di(user, oggi=None) -> tuple[list[Percorso], list[Percorso]]:
    """(in corso, completati) per la persona; i refresh in bozza non si vedono, gli annullati si saltano."""
    oggi = oggi or timezone.localdate()
    qs = (
        ProcedureAssignment.objects.filter(user=user)
        .exclude(status=AssignmentStatus.CANCELLED)
        .exclude(campaign__status=CampaignStatus.DRAFT)
        .select_related("campaign", "revision__document")
    )
    ordine = {}
    for cd in _ordine_documenti({a.campaign_id for a in qs}):
        ordine[(cd.campaign_id, cd.revision_id)] = cd.display_order
    per_campagna: dict[int, Percorso] = {}
    for a in qs:
        p = per_campagna.get(a.campaign_id)
        if p is None:
            p = per_campagna[a.campaign_id] = Percorso(campagna=a.campaign)
        p.righe.append(Riga(a, stato(a, oggi)))
        scad = a.due_date or a.campaign.due_date
        if scad and (p.scadenza is None or scad < p.scadenza):
            p.scadenza = scad
    for p in per_campagna.values():
        p.righe.sort(key=lambda r: (ordine.get((r.a.campaign_id, r.a.revision_id), 999), r.a.revision.document.code))
        p.giorni = (p.scadenza - oggi).days if p.scadenza else None
    in_corso = sorted((p for p in per_campagna.values() if not p.completato),
                      key=lambda p: (p.scadenza is None, p.scadenza or oggi))
    fatti = sorted((p for p in per_campagna.values() if p.completato),
                   key=lambda p: p.completato_il or timezone.now(), reverse=True)
    return in_corso, fatti


def _ordine_documenti(campagne_ids):
    from .models import ProcedureCampaignDocument

    if not campagne_ids:
        return []
    return ProcedureCampaignDocument.objects.filter(campaign_id__in=campagne_ids).only("campaign_id", "revision_id", "display_order")


def da_leggere(user) -> int:
    """Quanti documenti la persona ha ancora da leggere (badge del sotto-menu)."""
    return (
        ProcedureAssignment.objects.filter(
            user=user, status__in=[AssignmentStatus.ASSIGNED, AssignmentStatus.OPENED, AssignmentStatus.OVERDUE],
        )
        .exclude(campaign__status=CampaignStatus.DRAFT)
        .count()
    )


def contesto(request) -> dict:
    """Variabili comuni dell'intestazione e del sotto-menu del Refresh."""
    return {"gestore_refresh": puo_gestire(request), "n_da_leggere": da_leggere(request.user)}


# ---------------------------------------------------------------------------
# Lettore a passi
# ---------------------------------------------------------------------------

def verifica_superata(tentativi, soglia: int) -> bool:
    """Senza soglia basta averla fatta; con la soglia serve almeno un tentativo sopra la percentuale."""
    if not soglia:
        return bool(tentativi)
    for t in tentativi:
        tot = t.total_questions or 0
        if tot and round(100 * t.score / tot) >= soglia:
            return True
    return False


def prossima_nel_refresh(assignment):
    """Il prossimo documento ancora da leggere dello stesso refresh, nell'ordine del refresh."""
    from .models import ProcedureCampaignDocument

    ordine = {
        cd.revision_id: cd.display_order
        for cd in ProcedureCampaignDocument.objects.filter(campaign_id=assignment.campaign_id)
    }
    altre = list(
        ProcedureAssignment.objects.filter(campaign_id=assignment.campaign_id, user_id=assignment.user_id)
        .exclude(pk=assignment.pk)
        .filter(status__in=[AssignmentStatus.ASSIGNED, AssignmentStatus.OPENED, AssignmentStatus.OVERDUE])
        .select_related("revision__document")
    )
    altre.sort(key=lambda a: (ordine.get(a.revision_id, 999), a.revision.document.code))
    return altre[0] if altre else None


@dataclass
class Passo:
    n: int
    titolo: str
    nota: str
    fatto: bool = False
    ora: bool = False


@dataclass
class Sezione:
    numero: str
    titolo: str
    corpo: object
    cambiata: str = ""  # "" | aggiunto | modificato

    @property
    def ancora(self) -> str:
        return "p-" + (self.numero.replace(".", "") or "inizio")


def lettore(assignment, quiz, passo_richiesto: str = "") -> dict:
    """Tutto quello che serve al lettore: passi, differenze, testo a paragrafi, verifica e posizione nel refresh."""
    from . import esperienza as esp

    rev = assignment.revision
    doc = rev.document
    testo = ""
    try:
        testo = (rev.testo_estratto.testo or "") if rev.testo_estratto else ""
    except Exception:
        testo = ""

    rev_prec = None
    cambiamenti = None
    try:
        rev_prec = esp.revisione_precedente(doc, rev)
        if rev_prec is not None and testo:
            cambiamenti = esp.differenze(rev_prec.testo_estratto.testo, testo)
    except Exception:
        cambiamenti = None

    cambiati = {c.numero or c.titolo: c.tipo for c in (cambiamenti or []) if c.tipo != "tolto"}
    sezioni = []
    for p in esp.paragrafi(testo):
        righe = p.testo.split("\n", 1)
        corpo = righe[1] if (p.numero and len(righe) > 1) else (p.testo if not p.numero else "")
        sezioni.append(Sezione(p.numero, p.titolo, esp.con_glossario(corpo.strip()), cambiati.get(p.numero or p.titolo, "")))

    tentativi = list(quiz.attempts.filter(assignment=assignment).order_by("-submitted_at")) if quiz else []
    soglia = assignment.campaign.soglia_quiz or 0
    superata = verifica_superata(tentativi, soglia)
    confermata = assignment.read_confirmed_flag

    n_cambi = len(cambiamenti or [])
    passi = [
        Passo(1, "Cosa cambia", f"{n_cambi} paragraf{'o' if n_cambi == 1 else 'i'}" if cambiamenti else
              ("nessuna differenza nel testo" if cambiamenti is not None else "prima lettura")),
        Passo(2, "Leggi", f"{len(sezioni)} paragrafi" if sezioni else "documento originale"),
    ]
    if quiz:
        nq = len(quiz.questions or [])
        passi.append(Passo(3, "Verifica", f"{nq} domand{'a' if nq == 1 else 'e'}" + (f" · almeno {soglia}%" if soglia else "")))
    passi.append(Passo(4, "Conferma", "letto il " + assignment.read_confirmed_at.strftime("%d/%m") if confermata and assignment.read_confirmed_at else "dichiarazione"))

    numeri = [p.n for p in passi]
    try:
        corrente = int(passo_richiesto)
    except (TypeError, ValueError):
        corrente = 0
    if corrente not in numeri:
        if confermata:
            corrente = 4
        elif cambiamenti:
            corrente = 1
        else:
            corrente = 2
    for p in passi:
        p.ora = p.n == corrente
        if p.n == 3:
            p.fatto = bool(tentativi) and superata
        elif p.n == 4:
            p.fatto = confermata
        else:
            p.fatto = confermata or p.n < corrente
    idx = numeri.index(corrente)

    # Posizione nel refresh: «documento 2 di 3»
    stessi = list(
        ProcedureAssignment.objects.filter(campaign_id=assignment.campaign_id, user_id=assignment.user_id)
        .exclude(status=AssignmentStatus.CANCELLED)
        .values_list("pk", "status")
    )
    fatti = sum(1 for _pk, st in stessi if st == AssignmentStatus.READ_CONFIRMED)

    return {
        "passi": passi,
        "passo": corrente,
        "passo_prec": numeri[idx - 1] if idx > 0 else None,
        "passo_succ": passi[idx + 1] if idx + 1 < len(passi) else None,
        "rev_prec": rev_prec,
        "cambiamenti": cambiamenti,
        "sezioni": sezioni,
        "ha_testo": bool(testo.strip()),
        "tentativi": tentativi,
        "ultimo_tentativo": tentativi[0] if tentativi else None,
        "verifica_superata": superata,
        "puo_confermare": not quiz or not soglia or superata,
        "nel_refresh": {"totale": len(stessi), "fatti": fatti},
    }


# ---------------------------------------------------------------------------
# Gestione: creare, pubblicare, sollecitare, seguire
# ---------------------------------------------------------------------------

def avvisa_assegnati(campagna, user_ids) -> int:
    """Campanellino del portale a chi ha documenti da leggere nel refresh appena pubblicato."""
    from core.notifiche import invia_notifica

    from .tasks import _legacy_id_map

    user_ids = sorted(set(user_ids))
    if not user_ids:
        return 0
    n_doc = campagna.campaign_documents.count()
    scad = campagna.due_date.strftime("%d/%m/%Y") if campagna.due_date else "-"
    mappa = _legacy_id_map(user_ids)
    for uid in user_ids:
        invia_notifica(
            mappa.get(uid), "presa_visione",
            f"Refresh «{campagna.name}»: {n_doc} document{'o' if n_doc == 1 else 'i'} da rileggere entro il {scad}.",
            url_azione="/procedure-refresh/letture/",
        )
    return len(user_ids)


def salva_refresh(campagna, *, revisioni, user_ids, da_utente) -> int:
    """Allinea documenti e persone del refresh a quelli scelti. Ritorna quante letture nuove ha creato.

    Toglie solo dalle bozze: in un refresh pubblicato documenti e persone si aggiungono e basta
    (chi ha già letto resta come evidenza; per togliere una persona c'è «Annulla» nel dettaglio).
    """
    from .models import ProcedureCampaignDocument

    bozza = campagna.status == CampaignStatus.DRAFT
    voluti = [r.pk for r in revisioni]
    attuali = {cd.revision_id: cd for cd in campagna.campaign_documents.all()}
    if bozza:
        for rid, cd in attuali.items():
            if rid not in voluti:
                cd.delete()
    for i, r in enumerate(revisioni):
        cd = attuali.get(r.pk)
        if cd is None:
            ProcedureCampaignDocument.objects.create(campaign=campagna, revision=r, is_mandatory=True, display_order=i)
        elif cd.display_order != i:
            cd.display_order = i
            cd.save(update_fields=["display_order"])
    user_ids = set(int(u) for u in user_ids)
    if bozza:
        ProcedureAssignment.objects.filter(campaign=campagna).exclude(user_id__in=user_ids).delete()
        ProcedureAssignment.objects.filter(campaign=campagna).exclude(revision_id__in=voluti).delete()
    nuove = 0
    for uid in user_ids:
        for r in revisioni:
            _a, creata = ProcedureAssignment.objects.get_or_create(
                campaign=campagna, revision=r, user_id=uid,
                defaults={"assigned_by": da_utente, "due_date": campagna.due_date, "status": AssignmentStatus.ASSIGNED},
            )
            nuove += int(creata)
    if bozza:
        ProcedureAssignment.objects.filter(campaign=campagna).update(due_date=campagna.due_date)
    return nuove


def sollecita(campagna, *, da_utente=None) -> tuple[int, int]:
    """Sollecito a mano a chi non ha ancora letto: notifica nel portale + una mail a testa.

    Ritorna (persone sollecitate, mail inviate). Ogni lettura sollecitata ha l'evento «Reminder inviato».
    """
    import json

    from core.notifiche import invia_notifica

    from .models import ProcedureReadEvent, ReadEventType
    from .tasks import _legacy_id_map, _notification_email_map, _send_reminder_mail

    pendenti = list(
        ProcedureAssignment.objects.filter(
            campaign=campagna, status__in=[AssignmentStatus.ASSIGNED, AssignmentStatus.OPENED, AssignmentStatus.OVERDUE],
        ).select_related("user", "revision__document")
    )
    per_persona: dict[int, list] = {}
    for a in pendenti:
        per_persona.setdefault(a.user_id, []).append(a)
    if not per_persona:
        return 0, 0
    mappa = _legacy_id_map(list(per_persona))
    email = _notification_email_map(list(per_persona))
    scad = campagna.due_date.strftime("%d/%m/%Y") if campagna.due_date else "-"
    mail = 0
    for uid, righe in per_persona.items():
        invia_notifica(
            mappa.get(uid), "presa_visione",
            f"Promemoria refresh «{campagna.name}»: {len(righe)} document{'o' if len(righe) == 1 else 'i'} ancora da leggere (entro il {scad}).",
            url_azione="/procedure-refresh/letture/",
        )
        if _send_reminder_mail(
            righe[0].user, email.get(uid, ""), righe,
            subject=f"Promemoria: refresh «{campagna.name}»",
            intro=f"Hai ancora da leggere questi documenti del refresh «{campagna.name}» (entro il {scad}):",
        ):
            mail += 1
        for a in righe:
            ProcedureReadEvent.objects.create(
                assignment=a, event_type=ReadEventType.REMINDER_SENT, event_by=da_utente,
                notes="Sollecito dal dettaglio del refresh.", meta_json=json.dumps({"kind": "manuale"}),
            )
    return len(per_persona), mail


def griglia(campagna, oggi=None) -> dict:
    """Persone × documenti con lo stato di ogni lettura, per il dettaglio del refresh."""
    from .views import _user_department_map

    oggi = oggi or timezone.localdate()
    docs = [cd.revision for cd in campagna.campaign_documents.select_related("revision__document").order_by("display_order", "id")]
    righe: dict[int, dict] = {}
    for a in campagna.assignments.select_related("user", "revision__document", "campaign"):
        r = righe.setdefault(a.user_id, {"user": a.user, "celle": {}, "fatti": 0, "totale": 0})
        st = stato(a, oggi)
        r["celle"][a.revision_id] = {"a": a, "stato": st, "etichetta": etichetta(st)[0]}
        if st != "annullato":
            r["totale"] += 1
            r["fatti"] += int(st == "letto")
    reparti = _user_department_map([r["user"] for r in righe.values()])
    elenco = []
    for uid, r in righe.items():
        r["reparto"] = reparti.get(uid, "")
        r["celle_ord"] = [r["celle"].get(d.pk) for d in docs]
        r["completo"] = bool(r["totale"]) and r["fatti"] == r["totale"]
        r["pendenti"] = [c["a"] for c in r["celle"].values() if c["stato"] in ("da_leggere", "iniziato", "scaduto")]
        elenco.append(r)
    elenco.sort(key=lambda r: (r["completo"], (r["user"].last_name or r["user"].username).lower(), (r["user"].first_name or "").lower()))
    tot = sum(r["totale"] for r in elenco)
    fatti = sum(r["fatti"] for r in elenco)
    return {
        "docs": docs,
        "righe": elenco,
        "persone": len(elenco),
        "persone_complete": sum(1 for r in elenco if r["completo"]),
        "persone_mancanti": sum(1 for r in elenco if not r["completo"]),
        "letture": tot,
        "letture_fatte": fatti,
        "pct": round(100 * fatti / tot) if tot else 0,
        "scadute": sum(1 for r in elenco for c in r["celle"].values() if c["stato"] == "scaduto"),
    }


# ---------------------------------------------------------------------------
# Scheda persona (anagrafica, tab Formazione)
# ---------------------------------------------------------------------------

def storico_persona(legacy_user_id: int, limite: int = 12) -> dict | None:
    """Le procedure rilette da una persona (ultime ``limite``) e quante ne ha ancora da leggere.

    ``legacy_user_id`` è l'utente del portale legacy scritto sull'anagrafica (``utente_id``).
    None se la persona non ha un utente del portale: il riquadro non compare.
    """
    if not legacy_user_id:
        return None
    try:
        from core.models import Profile

        uid = Profile.objects.filter(legacy_user_id=int(legacy_user_id)).values_list("user_id", flat=True).first()
    except Exception:
        return None
    if not uid:
        return None
    lette = list(
        ProcedureAssignment.objects.filter(user_id=uid, status=AssignmentStatus.READ_CONFIRMED)
        .select_related("revision__document", "campaign")
        .order_by("-read_confirmed_at")[: limite + 1]
    )
    totale = ProcedureAssignment.objects.filter(user_id=uid, status=AssignmentStatus.READ_CONFIRMED).count()
    oggi = timezone.localdate()
    pendenti = list(
        ProcedureAssignment.objects.filter(
            user_id=uid, status__in=[AssignmentStatus.ASSIGNED, AssignmentStatus.OPENED, AssignmentStatus.OVERDUE],
        ).exclude(campaign__status=CampaignStatus.DRAFT).select_related("campaign")
    )
    return {
        "lette": lette[:limite],
        "totale": totale,
        "altre": max(0, totale - limite),
        "da_leggere": len(pendenti),
        "scadute": sum(1 for a in pendenti if scaduta_ora(a, oggi)),
    }
