"""«Pronti per l'audit»: requisito della procedura → prova nel portale → esito.

Ogni riga è letta dai dati, mai dichiarata a mano. Serve prima di un audit o di dare il
fascicolo al cliente: dice cosa si può dimostrare oggi e dove si completa il resto.
"""
from __future__ import annotations

from datetime import timedelta

from django.db.models import Q
from django.urls import reverse

from .part145_dossier import CLASSE_TARATURA, Sezione, _d

PRONTO, PARZIALE, MANCA = "Pronto", "Da completare", "Manca"
BADGE = {PRONTO: "ok", PARZIALE: "warn", MANCA: "ko"}
INTESTAZIONI = ["Esito", "Requisito", "Da dove viene", "Prova nel portale"]


def _esito(fatti, totale) -> str:
    if not totale or not fatti:
        return MANCA
    return PRONTO if fatti >= totale else PARZIALE


def _sezione(titolo="Pronti per l'audit") -> Sezione:
    return Sezione("audit_pronti", titolo, INTESTAZIONI,
                   nota="Cosa chiede la procedura e quale prova c'è nel portale. Non vede quello che è solo su carta.",
                   vuoto="Nessun requisito da controllare.")


def rapporti_allegati(asset_ids, dal, al) -> tuple[int, int]:
    """(con rapporto, totali) fra le manutenzioni eseguite nel periodo che per il piano vogliono un rapporto."""
    from ..models import MaintenanceInterventionTemplate as Piano
    from ..models import MaintenanceOccurrence as Occ

    fatte = Occ.objects.filter(asset_id__in=asset_ids, status=Occ.STATUS_DONE, completed_on__range=(dal, al)).filter(
        Q(plan__attachment_required=True) | Q(plan__maintenance_type=Piano.TYPE_CALIBRATION))
    return fatte.filter(attachments__isnull=False).distinct().count(), fatte.count()


def sezione_part145(*, processi, requisiti, attrezzature, controlli, scadute, oggi, processo_url,
                    persone=None, non_in_regola=0, corsi=0, audit_tipi=None) -> Sezione:
    """``persone``/``audit_tipi`` None = chi guarda non ha il permesso: la riga non compare."""
    s = _sezione()
    principali = [p for p in processi if p.regime == p.REGIME_PART145]
    dove = processo_url(principali[0]) if principali else None

    contratti = [r for r in requisiti if r.tipo == r.TIPO_CONTRATTO]
    validi = [r for r in contratti if r.data_scadenza and r.data_scadenza >= oggi]
    fino = max((r.data_scadenza for r in validi), default=None)
    s.aggiungi([PRONTO if validi else MANCA, "Contratto quadro in vigore", "MO-ID-009.24 §1",
                f"valido fino al {_d(fino)}" if validi else ("scaduto o senza data" if contratti else "non inserito")], dove)
    speciali = [p for p in processi if p.regime != p.REGIME_PART145]
    s.aggiungi([PRONTO if speciali else MANCA, "Processi speciali autorizzati", "MO-ID-009.24 Annesso 2",
                f"{len(speciali)} nel perimetro" if speciali else "nessuno nel perimetro"], dove)
    if persone is not None:
        s.aggiungi([PRONTO if persone else MANCA, "Personale abilitato", "MO-ID-009.24 Appendice 1",
                    f"{persone} persone abilitate"], dove)
        in_regola = max(0, persone - non_in_regola)
        esito = MANCA if not corsi or not persone else _esito(in_regola, persone)
        s.aggiungi([esito, "Formazione ogni 24 mesi", "MO-ID-009.24",
                    "nessun corso richiesto dal processo" if not corsi else f"{in_regola} su {persone} in regola"], dove)
    misura = [a for a in attrezzature if (controlli.get(a.pk) or {}).get("classe") == CLASSE_TARATURA
              or (a.asset_category_id and a.asset_category.label.strip().lower() == "controllo")]
    tarate = [a for a in misura if (c := controlli.get(a.pk)) and c["classe"] == CLASSE_TARATURA
              and c["prossima"] and not c["scaduta"]]
    s.aggiungi([_esito(len(tarate), len(misura)), "Strumenti di misura tarati", "MT CN 70 §6.12",
                f"{len(tarate)} su {len(misura)} con taratura in corso" if misura else "nessuno strumento individuato"], dove)
    s.aggiungi([PARZIALE if scadute else PRONTO, "Manutenzioni senza ritardi", "MT CN 07",
                f"{scadute} scadute" if scadute else "nessuna scaduta"], ("Vedi le scadenze", "#sez-scadenze"))
    con, tot = rapporti_allegati([a.pk for a in attrezzature], oggi - timedelta(days=365), oggi)
    s.aggiungi([_esito(con, tot), "Rapporti delle verifiche allegati", "MT CN 07",
                f"{con} su {tot} negli ultimi 12 mesi" if tot else "nessun piano con rapporto obbligatorio eseguito negli ultimi 12 mesi"],
               ("Apri i piani", reverse("assets:maintenance_plan_list")))
    if audit_tipi is not None:
        s.aggiungi([_esito(len(audit_tipi), 2), f"Audit di sistema e di prodotto {oggi.year}", "MT CN 70 §5.3",
                    f"{len(audit_tipi)} su 2 tipi" if audit_tipi else "nessuno"],
                   ("Apri gli audit", reverse("sistema_gestione:audit_index")))
    s.ordina(lambda r: (MANCA, PARZIALE, PRONTO).index(r[0]))
    return s


def sezione_processo(*, processi, righe_macchine, interventi, utensili, technical_plan, senza_revisione, registri,
                     processo_url, persone=None, non_qualificate=0, corsi=0) -> Sezione:
    """Processi con macchine qualificate (es. P11TF12, MT CN 69)."""
    from anagrafica.models_mpq import RegistroUtensile, VerificaMacchina

    s = _sezione()
    dove = processo_url(processi[0]) if processi else None
    macchine = [r for _, r in righe_macchine]
    ok = [r for r in macchine if r["operativa"]]
    s.aggiungi([_esito(len(ok), len(macchine)), "Macchine con verifica conforme in corso", "MT CN 69 §9",
                f"{len(ok)} su {len(macchine)}"], ("Vedi le macchine", "#sez-macchine"))
    qm_ids = [r["qualifica"].pk for r in macchine if r["qualifica"] is not None]
    ultime: dict = {}
    for v in VerificaMacchina.objects.filter(qualifica_id__in=qm_ids).order_by("-data", "-id").prefetch_related("misure"):
        ultime.setdefault(v.qualifica_id, v)
    provate = sum(1 for v in ultime.values() if v.documento or (v.strumento and v.misure.all()))
    s.aggiungi([_esito(provate, len(macchine)), "Misure e strumento della verifica (MOD.161)", "MT CN 69 §9",
                f"{provate} su {len(macchine)} con misure o rapporto firmato"], ("Vedi le macchine", "#sez-macchine"))
    s.aggiungi([MANCA if interventi else PRONTO, "Interventi valutati per la riqualifica", "MT CN 69 §9",
                f"{interventi} da valutare" if interventi else "nessuno in sospeso"], ("Vedi cosa sistemare", "#sez-aperte"))
    if persone is not None:
        in_regola = max(0, persone - non_qualificate)
        s.aggiungi([MANCA if not corsi or not persone else _esito(in_regola, persone),
                    "Personale abilitato e formato ogni 12 mesi", "MT CN 69",
                    "nessun corso richiesto dal processo" if not corsi else f"{in_regola} su {persone} in regola"], dove)
    s.aggiungi([PRONTO if utensili else MANCA, "Utensili critici", "MT CN 69 §8.2", f"{utensili} registrati"], dove)
    approvati = technical_plan - senza_revisione
    s.aggiungi([_esito(approvati, technical_plan), "Technical Plan approvati dal cliente", "MT CN 69 §8.1",
                f"{approvati} su {technical_plan}" if technical_plan else "nessuno"], dove)
    n_reg = RegistroUtensile.objects.filter(passo__revisione__plan__processo__in=processi).count()
    s.aggiungi([PRONTO if n_reg else MANCA, "Registro utensili critici (MOD.176)", "MT CN 69 §8.2.2",
                f"{n_reg} registri" + (f", {registri} in uso" if registri else "") if n_reg else "nessuno"], dove)
    s.ordina(lambda r: (MANCA, PARZIALE, PRONTO).index(r[0]))
    return s
