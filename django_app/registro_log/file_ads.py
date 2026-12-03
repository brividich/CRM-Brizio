"""File degli amministratori e salute della lettura di file, stampe e USB.

**Vista sempre aperta solo sugli amministratori.** Gli accessi ai file restano nel flusso «Riservati» e, per le persone,
si vedono solo dentro un'indagine. Gli account privilegiati (gruppi di amministratori in AD) e gli amministratori di
sistema nominati sono un'altra cosa: il provvedimento del Garante sugli AdS chiede proprio di registrare e poter
verificare la loro attività. Qui si vedono solo le loro righe dei file (non stampe né USB).

**Salute della lettura.** Per ogni fonte con file, stampe o USB accesi: ultima lettura, ultimo evento raccolto e quante
righe nelle ultime 24 ore e 7 giorni, **solo numeri, mai nomi né file**. Una fonte accesa che non porta righe da più di
``ORE_SILENZIO`` ore è segnalata qui, in Conformità (promemoria) e in «Le mie attività».
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from django.db.models import Count, Max, Q
from django.utils import timezone

from . import consulta, schede

CATEGORIE_FILE = ("file_letto", "file_modificato", "file_eliminato", "file_permessi")
OPERAZIONI = (("", "Tutte"), ("file_letto", "Aperti"), ("file_modificato", "Modificati o salvati"),
              ("file_eliminato", "Eliminati"), ("file_permessi", "Permessi cambiati"))
GRUPPI_RISERVATI = {
    "file": ("File", CATEGORIE_FILE),
    "stampe": ("Stampe", ("stampa",)),
    "usb": ("USB", ("usb_collegato", "usb_file_scritto", "usb_file_letto", "usb_file_eliminato")),
}
# Un file server acceso tace al massimo un fine settimana lungo: oltre, la lettura si è fermata.
ORE_SILENZIO = 72
PERIODI = consulta.PERIODI[:4]  # 24 ore, 7, 30, 90 giorni: il flusso Riservati si tiene 3 mesi di serie


@dataclass
class Filtri:
    giorni: str = "7"
    operazione: str = ""
    account: str = ""
    fonte: str = ""
    testo: str = ""

    def descrizione(self, righe: int | None = None, limite: int | None = None) -> str:
        from .models import FonteLog

        parti = [f"Periodo: {dict(PERIODI)[self.giorni].lower()}", "solo amministratori (account privilegiati e AdS)"]
        if self.operazione:
            parti.append(f"Operazione: {dict(OPERAZIONI)[self.operazione].lower()}")
        if self.account:
            parti.append(f"Amministratore: {self.account}")
        if self.fonte:
            parti.append(f"Fonte: {FonteLog.objects.filter(pk=int(self.fonte)).values_list('nome', flat=True).first() or self.fonte}")
        if self.testo:
            parti.append(f"Testo nel percorso: {self.testo}")
        if righe is not None:
            parti.append(f"{righe} righe" + (f" (prime {limite})" if limite and righe >= limite else ""))
        return " · ".join(parti)


def filtri_da(get) -> Filtri:
    f = Filtri()
    giorni = get.get("giorni") or ""
    f.giorni = giorni if giorni in dict(PERIODI) else "7"
    op = get.get("operazione") or ""
    f.operazione = op if op in dict(OPERAZIONI) else ""
    f.account = (get.get("account") or "").strip()[:150]
    fonte = get.get("fonte") or ""
    f.fonte = fonte if fonte.isdigit() else ""
    f.testo = (get.get("q") or "").strip()[:200]
    return f


def condizione_amministratori():
    """Le righe di un amministratore: segnate privilegiate alla lettura, o di un account oggi privilegiato o nominato."""
    from .raccoglitore import privilegiati

    try:
        nomi = sorted(privilegiati())
    except Exception:  # noqa: BLE001 - AD non letto: restano le righe già segnate
        nomi = []
    cond = Q(privilegiato=True)
    if nomi:
        cond |= schede.condizione_account(nomi)
    return cond


def base(f: Filtri):
    """Le righe dei file degli amministratori nel periodo, senza gli altri filtri (per riquadri e scelte)."""
    from .models import EventoRegistro

    return EventoRegistro.objects.filter(categoria__in=CATEGORIE_FILE,
                                         quando__gte=timezone.now() - timedelta(days=int(f.giorni))).filter(
        condizione_amministratori())


def elenco(f: Filtri):
    qs = base(f)
    if f.operazione:
        qs = qs.filter(categoria=f.operazione)
    if f.account:
        qs = qs.filter(schede.condizione_account([f.account]))
    if f.fonte:
        qs = qs.filter(fonte_id=int(f.fonte))
    if f.testo:
        qs = qs.filter(Q(oggetto__icontains=f.testo) | Q(host__icontains=f.testo))
    return qs


def riquadri(f: Filtri) -> list[dict]:
    """Un riquadro per operazione, contato con gli stessi filtri (tranne l'operazione) della tabella che apre."""
    senza_op = Filtri(giorni=f.giorni, account=f.account, fonte=f.fonte, testo=f.testo)
    conti = {r["categoria"]: r["n"] for r in elenco(senza_op).values("categoria").annotate(n=Count("id")).order_by()}
    out = []
    for codice, etichetta in OPERAZIONI[1:]:
        out.append({"codice": codice, "etichetta": etichetta, "n": conti.get(codice, 0), "attivo": f.operazione == codice})
    return out


def amministratori_visti(f: Filtri) -> list[str]:
    return list(base(f).exclude(account="").values_list("account", flat=True).distinct().order_by("account")[:200])


COLONNE_EXPORT = ["Quando", "Amministratore", "Operazione", "File o cartella", "Programma", "Sistema", "Da",
                  "Fonte", "Giorno archivio", "Riga"]


def righe_export(qs, limite: int = consulta.LIMITE_EXPORT) -> list[list]:
    etichette = dict(OPERAZIONI)
    return [[timezone.localtime(e.quando).strftime("%d/%m/%Y %H:%M:%S"), e.account,
             etichette.get(e.categoria, e.categoria), e.oggetto, e.tipo_accesso, e.host, e.ip_origine, e.fonte_nome,
             e.archivio_giorno or "", e.archivio_riga or ""] for e in qs.order_by("-quando", "-id")[:limite]]


# ── Salute della lettura (solo numeri) ───────────────────────────────────────


def _gruppi_accesi(fonte) -> list[str]:
    accesi = []
    if fonte.audit_file:
        accesi.append("file")
    if fonte.audit_stampe:
        accesi.append("stampe")
    if fonte.audit_usb:
        accesi.append("usb")
    return accesi


def salute(ora=None) -> list[dict]:
    """Una riga per fonte attiva con file, stampe o USB accesi: lettura, ultimo evento, righe 24 ore e 7 giorni.

    ``stato``: ``ok`` | ``muta`` (nessuna riga da oltre ``ORE_SILENZIO`` ore) | ``mai`` (nessuna riga negli ultimi
    7 giorni e nessuna prima) | ``lettura`` (la fonte stessa non risponde).
    """
    from .models import EventoRegistro, FonteLog
    from .stato import fonte_risponde

    ora = ora or timezone.now()
    da_7 = ora - timedelta(days=7)
    da_24 = ora - timedelta(hours=24)
    fonti = [f for f in FonteLog.objects.filter(attiva=True).order_by("nome") if _gruppi_accesi(f)]
    if not fonti:
        return []
    righe = []
    for f in fonti:
        accesi = _gruppi_accesi(f)
        categorie = [c for g in accesi for c in GRUPPI_RISERVATI[g][1]]
        qs = EventoRegistro.objects.filter(fonte_id=f.pk, categoria__in=categorie)
        agg = qs.filter(quando__gte=da_7).aggregate(
            n7=Count("id"), n24=Count("id", filter=Q(quando__gte=da_24)), ultimo=Max("quando"))
        ultimo = agg["ultimo"] or qs.aggregate(u=Max("quando"))["u"]
        per_gruppo = []
        for g in accesi:
            n = qs.filter(quando__gte=da_24, categoria__in=GRUPPI_RISERVATI[g][1]).count()
            per_gruppo.append({"codice": g, "etichetta": GRUPPI_RISERVATI[g][0], "n24": n})
        if not fonte_risponde(f, ora):
            stato, frase = "lettura", (f.ultimo_errore[:200] or "L'ultima lettura della fonte non è riuscita.")
        elif not ultimo:
            stato, frase = "mai", "Nessuna riga ancora: controllare GPO di audit e voci di controllo (SACL) sulle cartelle."
        elif ora - ultimo > timedelta(hours=ORE_SILENZIO):
            ore = int((ora - ultimo).total_seconds() // 3600)
            stato, frase = "muta", f"Nessuna riga da {ore} ore (oltre {ORE_SILENZIO}): la raccolta potrebbe essersi fermata."
        else:
            stato, frase = "ok", "Arrivano righe."
        righe.append({"fonte": f, "nome": f.nome, "accesi": [GRUPPI_RISERVATI[g][0] for g in accesi],
                      "livello_file": f.get_audit_file_display() if f.audit_file else "",
                      "ultima_lettura": f.ultima_lettura_il, "ultimo_evento": ultimo, "n24": agg["n24"], "n7": agg["n7"],
                      "per_gruppo": per_gruppo, "stato": stato, "frase": frase})
    return righe


def da_sistemare(ora=None) -> list[dict]:
    """Le fonti la cui lettura di file, stampe o USB non porta righe (per i promemoria di Conformità)."""
    return [r for r in salute(ora) if r["stato"] in ("muta", "mai")]
