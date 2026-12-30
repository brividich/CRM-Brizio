"""MOD.128 — configurazione proposta di un processo (P11TF12 e PART 145), da confermare con un clic.

Ogni proposta dice cosa verrebbe aggiunto e si applica solo se spuntata; quello che c'è già
non si ripropone e non si sovrascrive. ``certa`` = viene dalla procedura in vigore (già spuntata);
le altre vanno confermate da chi conosce il caso (processi speciali, persone, contratto, tarature).
Nessun dato di cliente o persona è scritto qui: arriva dal database o da chi compila.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from django.db import transaction

SIGLA_P11 = "P11TF12"

# MT CN 69 §9: criteri della verifica della macchina (rapporto MOD.161).
PARAMETRI_P11 = [
    # nome, tipo, unità, tolleranza %, minimo, punti
    ("Giri mandrino", "TOLLERANZA", "giri/min", "10", None, 3),
    ("Avanzamento asse X", "TOLLERANZA", "mm/min", "15", None, 3),
    ("Avanzamento asse Y", "TOLLERANZA", "mm/min", "15", None, 3),
    ("Avanzamento asse Z", "TOLLERANZA", "mm/min", "15", None, 3),
    ("Pressione refrigerante interno", "MINIMO", "bar", None, "4.1", 1),
    ("Blocco macchina per mancanza refrigerante", "PROVA", "", None, None, 1),
]
RIFERIMENTI = {
    SIGLA_P11: [("MT CN 69", "Istruzione tecnica"), ("MOD.161", "Verifica della macchina"),
                ("MOD.176", "Registro utensili critici")],
    "PART145": [("MO-ID-009.24", "Accordo con l'organizzazione di manutenzione"), ("MT CN 70", "Memoria tecnica PART 145"),
                ("MT CN 17", "Attrezzature, utensili, strumenti")],
}
# Piani che per il cliente contano solo con il rapporto allegato.
_PIANI_CON_PROVA = re.compile(r"\b(cinematica|sat|tus|vap|vts|tpr)\b", re.IGNORECASE)
CODICE_PIANO_TARATURA = "taratura-macchine-di-misura"


def profilo(processo) -> str:
    """«P11TF12», «PART145» o vuoto: gli altri processi non hanno una configurazione proposta."""
    if (processo.sezione_sigla or "").strip().upper() == SIGLA_P11:
        return SIGLA_P11
    return "PART145" if processo.regime == processo.REGIME_PART145 else ""


def _corso_piu_seguito(testo, persone=None):
    """(corso, quante persone lo hanno fatto) fra i corsi col testo nel titolo."""
    from django.db.models import Count

    from ..models import TrainingCourse, TrainingDeadline

    qs = TrainingDeadline.objects.filter(corso__titolo__icontains=testo, data_ultimo_completamento__isnull=False)
    if persone is not None:
        qs = qs.filter(legacy_anagrafica_id__in=persone)
    top = (qs.values("corso_id").annotate(n=Count("legacy_anagrafica_id", distinct=True)).order_by("-n", "-corso_id").first())
    return (TrainingCourse.objects.get(pk=top["corso_id"]), top["n"]) if top else (None, 0)


def _attrezzature(processo):
    from assets.models import Asset
    from assets.services.part145 import attrezzature_processo

    return list(attrezzature_processo(processo).exclude(status=Asset.STATUS_RETIRED).order_by("asset_tag"))


def proposte(processo) -> list[dict]:
    """Cosa manca, pronto da applicare: ``{chiave, titolo, dettaglio, certa, tipo, scelte}``.

    ``tipo``: «voce» (una spunta), «elenco» (una spunta per scelta), «date» (una data per scelta),
    «contratto» (riferimento e scadenza).
    """
    from assets.models import MaintenanceInterventionTemplate as Piano
    from assets.models import MaintenanceOccurrence

    from ..models_mpq import AbilitazioneProcesso, ProcessoQualificato, RequisitoMacchina, RequisitoQualifica

    quale = profilo(processo)
    if not quale:
        return []
    out = []

    def voce(chiave, titolo, dettaglio, *, certa=True, tipo="voce", scelte=None):
        out.append({"chiave": chiave, "titolo": titolo, "dettaglio": dettaglio, "certa": certa, "tipo": tipo,
                    "scelte": scelte or []})

    presenti = {r.codice.strip().upper() for r in processo.riferimenti.all()}
    mancano = [c for c, _ in RIFERIMENTI[quale] if c not in presenti]
    if mancano:
        voce("riferimenti", "Documenti di riferimento", ", ".join(mancano))

    if quale == SIGLA_P11:
        if not processo.frequenza_macchine_mesi:
            voce("frequenza", "Qualifica macchine ogni 12 mesi", "MT CN 69 §9")
        if not processo.requisiti_macchina.filter(tipo=RequisitoMacchina.TIPO_VERIFICA, piano__isnull=False).exists():
            for piano in Piano.objects.filter(is_active=True, label__icontains=SIGLA_P11).order_by("pk"):
                voce(f"piano_{piano.pk}", f"Collega il piano «{piano.label}»",
                     "si chiude solo con le misure e aggiorna la qualifica della macchina")
        if not processo.parametri_verifica.exists():
            voce("parametri", "Voci della verifica (MOD.161)",
                 "giri ±10%, avanzamenti ±15% per asse, refrigerante interno almeno 4,1 bar, blocco per mancanza refrigerante")
        if not processo.requisiti_persona.filter(tipo="corso").exists():
            persone = processo.abilitazioni.filter(stato=AbilitazioneProcesso.STATO_ATTIVA).values_list("legacy_anagrafica_id", flat=True)
            corso, n = _corso_piu_seguito(SIGLA_P11, list(persone))
            if corso:
                voce("corso_12", f"Corso ogni 12 mesi: {corso.titolo}",
                     f"corso {corso.codice}, già fatto da {n} abilitati. Diventa obbligatorio per chi è abilitato")
        return out

    if not processo.requisiti_persona.filter(tipo="corso").exists():
        corso, n = _corso_piu_seguito("PART 145")
        if corso:
            voce("corso_24", f"Corso ogni 24 mesi: {corso.titolo}",
                 f"corso {corso.codice}, fatto da {n} persone. Diventa obbligatorio per chi è abilitato")
    attrezzi = _attrezzature(processo)
    ids = [a.pk for a in attrezzi]
    piani = Piano.objects.filter(is_active=True, attachment_required=False,
                                 pk__in=MaintenanceOccurrence.objects.filter(
                                     asset_id__in=ids, status=MaintenanceOccurrence.STATUS_OPEN).values("plan_id"))
    scelte = []
    for piano in piani.order_by("label", "pk"):
        if piano.maintenance_type == Piano.TYPE_CALIBRATION or _PIANI_CON_PROVA.search(piano.label):
            n = (MaintenanceOccurrence.objects.filter(plan=piano, status=MaintenanceOccurrence.STATUS_OPEN)
                 .values("asset_id").distinct().count())
            scelte.append((str(piano.pk), f"{piano.label} · vale per tutte le {n} macchine del piano"))
    if scelte:
        voce("prova", "Rapporto obbligatorio alla chiusura",
             "senza allegato la manutenzione non si chiude; «Fatta oggi» non è più disponibile per questi piani",
             tipo="elenco", scelte=scelte)

    speciali = (ProcessoQualificato.objects.filter(cliente_id=processo.cliente_id, perimetro_part145=False,
                                                   stato=ProcessoQualificato.STATO_ATTIVO)
                .exclude(regime=ProcessoQualificato.REGIME_PART145).order_by("nome"))
    if speciali:
        voce("perimetro", "Processi speciali nel perimetro Part 145", "spunta quelli dell'Annesso 2 di MO-ID-009.24",
             certa=False, tipo="elenco", scelte=[(str(p.pk), p.nome) for p in speciali])
    if not processo.requisiti.filter(tipo=RequisitoQualifica.TIPO_CONTRATTO, attivo=True).exists():
        voce("contratto", "Contratto quadro", "riferimento e scadenza: 90 giorni prima compare fra le scadenze",
             certa=False, tipo="contratto")
    candidati = _persone_da_abilitare(processo)
    if candidati:
        voce("persone", "Persone da abilitare",
             "hanno fatto la formazione PART 145 negli ultimi 24 mesi: spunta quelle dell'elenco di MO-ID-009.24",
             certa=False, tipo="elenco", scelte=candidati)
    senza = _misura_senza_taratura(attrezzi)
    if senza:
        voce("tarature", "Taratura annuale delle macchine di misura",
             "scrivi la data dell'ultimo certificato: nasce la prossima scadenza, con certificato obbligatorio",
             certa=False, tipo="date", scelte=[(str(a.pk), f"{a.asset_tag} · {a.name}") for a in senza])
    return out


def _persone_da_abilitare(processo) -> list[tuple[str, str]]:
    from django.utils import timezone

    from ..models import TrainingDeadline
    from ..models_mpq import _add_months
    from ..views_mpq import _nomi_map
    from .in_forza import mai_candidati_ids

    oggi = timezone.localdate()
    fatte = {i for i, quando in TrainingDeadline.objects.filter(
        corso__titolo__icontains="PART 145", data_ultimo_completamento__isnull=False)
        .values_list("legacy_anagrafica_id", "data_ultimo_completamento") if _add_months(quando, 24) >= oggi}
    fatte -= set(processo.abilitazioni.values_list("legacy_anagrafica_id", flat=True)) | set(mai_candidati_ids())
    nomi = _nomi_map(fatte)
    return sorted(((str(i), nomi[i]) for i in fatte if nomi.get(i)), key=lambda t: t[1].casefold())


def _misura_senza_taratura(attrezzi) -> list:
    """Macchine di misura (categoria «Controllo») senza un piano di taratura applicato."""
    from assets.services.part145_dossier import CLASSE_TARATURA, _controlli_attrezzi

    misura = [a for a in attrezzi if a.asset_category_id and a.asset_category.label.strip().lower() == "controllo"]
    classi = _controlli_attrezzi([a.pk for a in misura])
    return [a for a in misura if classi[a.pk]["classe"] != CLASSE_TARATURA]


def _data(valore):
    try:
        return date.fromisoformat((valore or "").strip())
    except ValueError:
        return None


def applica(processo, post, *, user=None) -> list[str]:
    """Applica le proposte spuntate (ricalcolate adesso: niente di già fatto o fuori elenco). Ritorna cosa è cambiato."""
    from assets.models import MaintenanceInterventionTemplate as Piano
    from assets.models import MaintenancePlanAssignment

    from ..models_mpq import (
        AbilitazioneProcesso,
        ParametroVerificaMacchina,
        ProcessoQualificato,
        RequisitoMacchina,
        RequisitoPersona,
        RequisitoQualifica,
        RiferimentoProcesso,
        _add_months,
    )
    from .mpq_macchine import _log
    from .mpq_ruoli import imposta_ruoli, ruolo_standard

    quale = profilo(processo)
    spunte = set(post.getlist("voce"))
    fatto = []
    with transaction.atomic():
        for p in proposte(processo):
            chiave = p["chiave"]
            ammesse = {v for v, _ in p["scelte"]}
            scelte = [v for v in post.getlist(chiave) if v in ammesse]
            if p["tipo"] == "voce" and chiave not in spunte:
                continue
            if chiave == "riferimenti":
                presenti = {r.codice.strip().upper() for r in processo.riferimenti.all()}
                for codice, nota in RIFERIMENTI[quale]:
                    if codice not in presenti:
                        RiferimentoProcesso.objects.create(processo=processo, codice=codice, note=nota,
                                                           tipo=RiferimentoProcesso.TIPO_SPECIFICA)
            elif chiave == "frequenza":
                processo.frequenza_macchine_mesi = 12
                processo.save(update_fields=["frequenza_macchine_mesi", "updated_at"])
            elif chiave.startswith("piano_"):
                piano = Piano.objects.get(pk=int(chiave.split("_")[1]))
                RequisitoMacchina.objects.create(processo=processo, tipo=RequisitoMacchina.TIPO_VERIFICA, piano=piano,
                                                 descrizione="Qualifica annuale della macchina (MOD.161)")
            elif chiave == "parametri":
                for n, (nome, tipo, unita, toll, minimo, punti) in enumerate(PARAMETRI_P11):
                    ParametroVerificaMacchina.objects.create(
                        processo=processo, nome=nome, tipo=tipo, unita=unita, ordine=n, punti=punti,
                        tolleranza_pct=Decimal(toll) if toll else None,
                        valore_minimo=Decimal(minimo) if minimo else None)
            elif chiave in ("corso_12", "corso_24"):
                if quale == SIGLA_P11:
                    persone = list(processo.abilitazioni.filter(stato=AbilitazioneProcesso.STATO_ATTIVA)
                                   .values_list("legacy_anagrafica_id", flat=True))
                    corso, _n = _corso_piu_seguito(SIGLA_P11, persone)
                else:
                    corso, _n = _corso_piu_seguito("PART 145")
                RequisitoPersona.objects.create(processo=processo, tipo=RequisitoPersona.TIPO_CORSO, corso=corso,
                                                frequenza_mesi=int(chiave.split("_")[1]))
            elif chiave == "prova":
                if not scelte:
                    continue
                for piano in Piano.objects.filter(pk__in=scelte):
                    piano.attachment_required = True
                    piano.save(update_fields=["attachment_required", "updated_at"])
            elif chiave == "perimetro":
                if not scelte:
                    continue
                for altro in ProcessoQualificato.objects.filter(pk__in=scelte):
                    altro.perimetro_part145 = True
                    altro.save(update_fields=["perimetro_part145", "updated_at"])
                    _log(altro, "Messo nel perimetro Part 145", user=user)
            elif chiave == "contratto":
                nome, scadenza = (post.get("contratto_nome") or "").strip(), _data(post.get("contratto_scadenza"))
                if not nome and not scadenza:
                    continue
                if not nome or not scadenza:
                    raise ValueError("Contratto quadro: servono riferimento e scadenza.")
                RequisitoQualifica.objects.create(
                    processo=processo, tipo=RequisitoQualifica.TIPO_CONTRATTO, descrizione=nome[:255],
                    stato=RequisitoQualifica.STATO_SODDISFATTO, data_scadenza=scadenza)
            elif chiave == "persone":
                if not scelte:
                    continue
                ruolo = ruolo_standard(processo, "PART145")
                for legacy_id in scelte:
                    ab = AbilitazioneProcesso.objects.create(processo=processo, legacy_anagrafica_id=int(legacy_id),
                                                             is_qualificato=False)
                    imposta_ruoli(ab, [ruolo])
            elif chiave == "tarature":
                from django.utils import timezone

                date_ok = [(v, _data(post.get(f"taratura_{v}"))) for v in ammesse]
                date_ok = [(v, d) for v, d in date_ok if d]
                if any(d > timezone.localdate() for _, d in date_ok):
                    raise ValueError("La data dell'ultima taratura non può essere futura.")
                if not date_ok:
                    continue
                piano, _c = Piano.objects.get_or_create(code=CODICE_PIANO_TARATURA, defaults={
                    "label": "Taratura macchine di misura", "maintenance_type": Piano.TYPE_CALIBRATION,
                    "execution_mode": Piano.MODE_EXTERNAL, "attachment_required": True})
                for asset_id, ultima in date_ok:
                    MaintenancePlanAssignment.objects.create(
                        plan=piano, target_type=MaintenancePlanAssignment.TARGET_ASSET, asset_id=int(asset_id),
                        frequency=MaintenancePlanAssignment.FREQ_YEARS, interval=1, warning_days=60,
                        first_due_date=_add_months(ultima, 12))
                scelte = [v for v, _ in date_ok]
            fatto.append(p["titolo"] + (f" ({len(scelte)})" if scelte else ""))
        if fatto:
            _log(processo, "Configurazione completata", ", ".join(fatto), user=user)
    return fatto
