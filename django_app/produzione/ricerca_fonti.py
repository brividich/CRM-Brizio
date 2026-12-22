"""Fonte di «Cerca o vai a…» e dell'Assistente AI per gli Articoli (P/N) di Produzione.

Il link porta alla scheda stabile del P/N (``produzione:pn`` → ``/produzione/pn/<P/N>/``), che è
``@login_required`` + ACLMiddleware (``produzione.view``), senza filtri per riga.

Il brano riporta l'anagrafica del P/N, il riepilogo precalcolato (OP, report CMM, Cpk), i programmi CMM con
i loro report, le quote da guardare (sotto obiettivo, in deriva o fuori nell'ultimo report), gli OP con i
loro documenti di produzione (``DocumentoOP``: tipo, titolo, revisione, data, cartella, note). Restano fuori
le SMO (brani propri ``smo:`` col permesso SMO), KICK-OFF e FAI (in pagina solo con ``tasks_view``) e i nomi di
capocommessa e incaricato degli OP.
"""
from __future__ import annotations

import logging
from collections import defaultdict

from django.db.models import Q
from django.urls import reverse

from core.ricerca_contenuti import Brano, Fonte, parole, riga

logger = logging.getLogger(__name__)

MAX_OP = 40          # OP per P/N nel brano (dai più recenti)
MAX_QUOTE = 25       # quote da guardare per P/N


def _puo_aprire(request, path: str) -> bool:
    """Stessa decisione dell'``ACLMiddleware`` sulla pagina che il link apre. Fail-closed."""
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return False
    try:
        from core.ricerca_contenuti import acl_consente

        return acl_consente(request, path)
    except Exception:
        logger.warning("ricerca_fonti produzione: ACL di %s non valutata", path, exc_info=True)
        return False


def _num(valore, cifre: int = 2) -> str:
    if valore is None:
        return ""
    return f"{valore:.{cifre}f}".replace(".", ",")


class FonteArticoli(Fonte):
    chiave = "articolo"
    tipo = "articolo"
    etichetta = "Articoli P/N"
    modello_firma = ("produzione.ArticoloPN", "modificato_il")

    def puo_vedere(self, request) -> bool:
        return _puo_aprire(request, reverse("produzione:pn", args=["PN"]))

    def cerca(self, request, q: str) -> list[dict]:
        from tasks.identity import normalize_part_number

        from .models import ArticoloPN
        from .services import url_pn

        filtro = Q()
        for parola in parole(q):
            filtro &= (Q(pn__icontains=normalize_part_number(parola)) | Q(descrizione__icontains=parola)
                       | Q(cliente__icontains=parola) | Q(disegno__icontains=parola)
                       | Q(famiglia__icontains=parola) | Q(materiale__icontains=parola))
        righe = []
        for a in ArticoloPN.objects.filter(filtro).order_by("pn")[: self.limite]:
            sub = [a.cliente, dict(ArticoloPN.STATI).get(a.stato_effettivo, "in archivio")]
            if a.n_op:
                sub.append(f"{a.n_op} OP")
            if a.n_report:
                sub.append(f"{a.n_report} report CMM")
            righe.append({
                "label": a.pn,
                "sub": " · ".join(x for x in sub if x),
                "preview": a.descrizione[:160],
                "url": url_pn(a.pn),
            })
        # OP letti solo nei report CMM (storico): quelli del portale li trova Gestione anomalie
        testo = q.strip()
        if len(testo) >= 4 and any(c.isdigit() for c in testo):
            from . import ordini_report
            from .services import url_op

            for o in ordini_report.solo_da_report().filter(op__icontains=testo)[: max(0, self.limite - len(righe))]:
                righe.append({
                    "label": o.op,
                    "sub": " · ".join(x for x in (o.pn, f"{o.n_report} report CMM", f"ultimo {o.ultimo:%d/%m/%Y}" if o.ultimo else "") if x),
                    "preview": "OP ricavato dai report CMM (storico)",
                    "url": url_op(ordini_report.come_op(o)),
                })
        return righe

    # ── assistente ──

    def _dati_collegati(self) -> dict:
        """Tutto quello che serve ai brani, in poche query (non una per P/N)."""
        from django.db.models import Count, Max

        from core import ordini_produzione as op_db
        from tasks.identity import normalize_part_number

        from .models import DocumentoOP, ReportCMM

        programmi = defaultdict(list)
        for r in (ReportCMM.objects.filter(righe__gt=0, escluso=False).values("pn", "programma_base")
                  .annotate(n=Count("id"), ultima=Max("data"), con_fuori=Count("id", filter=Q(fuori__gt=0)))
                  .order_by("pn", "-ultima")):
            programmi[r["pn"]].append(r)

        # Solo le prime MAX_QUOTE quote da guardare di ogni P/N, lette per chiave (non tutte le righe della tabella).
        from .report_cmm_indice import quote_da_guardare_per_pn

        quote = quote_da_guardare_per_pn(MAX_QUOTE, (
            "pn", "prog", "nome", "caratteristica", "nominale", "lsl", "usl", "n", "indice",
            "verdetto", "deriva", "deriva_verso", "fuori_ultimo", "n_fuori", "ultima_data"))

        ops = defaultdict(list)
        try:
            for o in op_db.elenco():  # dal più recente
                pn = normalize_part_number(o.get("pn"))
                if pn and len(ops[pn]) < MAX_OP:
                    ops[pn].append(o)
        except Exception:
            logger.warning("ricerca_fonti produzione: elenco OP non letto", exc_info=True)

        # OP letti solo nei report: storico, dal più recente
        from . import ordini_report

        op_report = defaultdict(list)
        for op, pn, n, ultimo in ordini_report.solo_da_report().values_list("op", "pn", "n_report", "ultimo"):
            if len(op_report[pn]) < MAX_OP:
                op_report[pn].append(f"{op} ({n} report{f', ultimo {ultimo:%d/%m/%Y}' if ultimo else ''})")

        documenti = defaultdict(list)
        for d in DocumentoOP.objects.select_related("tipo").order_by("op", "tipo__ordine", "-data"):
            documenti[d.op.strip().lower()].append(d)

        return {"programmi": programmi, "quote": quote, "ops": ops, "op_report": op_report, "documenti": documenti}

    def brani(self):
        from .models import ArticoloPN

        dati = self._dati_collegati()
        for a in ArticoloPN.objects.order_by("pn"):
            try:
                yield self._brano(a, dati)
            except Exception:
                logger.warning("ricerca_fonti: articolo %s non letto", a.pk, exc_info=True)

    def _brano(self, a, dati: dict) -> Brano:
        from .models import ArticoloPN
        from .services import url_pn

        stato = dict(ArticoloPN.STATI).get(a.stato_effettivo, "In archivio (nessuna attività)")
        righe = [
            riga("P/N", a.pn),
            riga("Descrizione", a.descrizione),
            riga("Cliente", a.cliente),
            riga("Disegno", a.disegno),
            riga("Revisione", a.revisione),
            riga("Materiale", a.materiale),
            riga("Famiglia", a.famiglia),
            riga("Stato", stato + ("" if a.stato else " (dall'attività degli ultimi 12 mesi)")),
            riga("Origine anagrafica", a.get_origine_display()),
            riga("Note", a.note),
            riga("OP totali", a.n_op),
            riga("OP aperti", a.op_aperti),
            riga("Report CMM totali", a.n_report),
            riga("Report CMM ultimi 12 mesi", a.n_report_12m),
            riga("Report con quote fuori negli ultimi 30 giorni", a.fuori_30g),
            riga("Ultimo report CMM", a.ultimo_report),
            riga("Cpk peggiore (quote in uso)", _num(a.cpk_peggiore)),
            riga("Quote al limite o non capaci", a.quote_non_capaci),
            riga("Quote in deriva", a.quote_deriva),
            riga("Quote fuori nell'ultimo report", a.quote_fuori_ultimo),
            riga("Salute CMM (0-100)", a.salute),
            riga("Rischio massimo che il prossimo pezzo esca", f"{a.rischio_max * 100:.0f}%" if a.rischio_max is not None else ""),
            riga("Analisi su pezzi", a.analisi_finestra),
            riga("Analisi calcolata il", a.analisi_il),
        ]
        programmi = dati["programmi"].get(a.pn, [])
        if programmi:
            righe.append(f"Programmi CMM ({len(programmi)}):")
            for p in programmi:
                parti = [p["programma_base"] or "(senza nome)", f"{p['n']} report"]
                if p["con_fuori"]:
                    parti.append(f"{p['con_fuori']} con quote fuori")
                if p["ultima"]:
                    parti.append(f"ultimo {p['ultima']:%d/%m/%Y}")
                righe.append("- " + " · ".join(parti))
        op_report = dati["op_report"].get(a.pn, [])
        if op_report:
            righe.append(f"OP letti nei report CMM, non in Gestione anomalie (i {len(op_report)} più recenti): " + "; ".join(op_report))
        quote = dati["quote"].get(a.pn, [])
        if quote:
            righe.append(f"Quote da guardare ({len(quote)}):")
            for q in quote:
                motivi = []
                if q["fuori_ultimo"]:
                    motivi.append("fuori nell'ultimo report")
                if q["deriva"]:
                    motivi.append("in deriva" + (f" verso il limite {q['deriva_verso']}" if q["deriva_verso"] else ""))
                if q["verdetto"]:
                    motivi.append(q["verdetto"])
                limiti = " / ".join(x for x in (_num(q["lsl"], 3), _num(q["usl"], 3)) if x)
                parti = [f"{q['nome']}" + (f" ({q['caratteristica']})" if q["caratteristica"] else ""),
                         f"programma {q['prog']}" if q["prog"] else "",
                         f"nominale {_num(q['nominale'], 3)}" + (f", limiti {limiti}" if limiti else ""),
                         f"indice {_num(q['indice'])}" if q["indice"] is not None else "",
                         f"{q['n']} pezzi" if q["n"] else "",
                         f"{q['n_fuori']} fuori" if q["n_fuori"] else "",
                         ", ".join(motivi)]
                righe.append("- " + " · ".join(x for x in parti if x))
        ops = dati["ops"].get(a.pn, [])
        if ops:
            righe.append(f"OP (ultimi {len(ops)}):")
            for o in ops:
                docs = dati["documenti"].get((o.get("op") or "").strip().lower(), [])
                parti = [o.get("op") or "", o.get("stato") or ""]
                if docs:
                    parti.append("documenti: " + "; ".join(self._documento(d) for d in docs))
                righe.append("- " + " · ".join(x for x in parti if x))
        return Brano(
            chiave=f"{self.prefisso}{a.pk}",
            titolo=f"P/N {a.pn}" + (f" — {a.descrizione}" if a.descrizione else ""),
            url=url_pn(a.pn),
            righe=righe,
            contesto="Produzione · Articolo (P/N)" + (f" · {a.cliente}" if a.cliente else ""),
        )

    @staticmethod
    def _documento(d) -> str:
        parti = [d.tipo.etichetta, d.titolo, f"rev. {d.revisione}" if d.revisione else "",
                 f"{d.data:%d/%m/%Y}" if d.data else "", d.percorso, d.note]
        return " ".join(x for x in parti if x)

    def firma(self) -> tuple:
        from django.db.models import Count, Max

        from .models import ArticoloPN, DocumentoOP

        r = ArticoloPN.objects.aggregate(u=Max("riepilogo_il"), a=Max("analisi_il"))
        d = DocumentoOP.objects.aggregate(n=Count("pk"), u=Max("modificato_il"))
        extra = [r["u"], r["a"], d["n"], d["u"]]
        return super().firma() + tuple(str(x) for x in extra)


FONTI = [FonteArticoli()]
