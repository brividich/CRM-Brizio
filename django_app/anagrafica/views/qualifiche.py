"""Viste anagrafica — Qualifiche, skill matrix e DPI.

Spacchettamento di ``anagrafica/views.py`` (18/10/2026): le funzioni condivise stanno in
``_helpers`` e si chiamano ``_helpers.nome`` così i test patchano un solo punto.
"""
from __future__ import annotations

import logging

from django.contrib import messages
from django.db.models import Count, Q
from django.http import (
    HttpResponse,
    HttpResponseForbidden,
)
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
# Alias esplicito: in questo file `timezone` è già importato dentro varie
# funzioni (come `tz`/`_tz`) e `datetime.timezone` è un'altra cosa ancora.
from django.views.decorators.http import require_POST

from ..scadenze_soglie import GIORNI_PREAVVISO, GIORNI_URGENTE

from django.contrib.auth.decorators import login_required
from core import naming
from core.csv_export import BOM, CSV_CONTENT_TYPE, safe_csv_writer
from core.legacy_anagrafica import (
    fetch_anagrafica_rows,
)
from core.legacy_utils import get_legacy_user
from core.permessi.impostazioni import impostazioni_o

from ..models import (
    DipendenteQualifica,
    QualificaSessione,
    TipoQualifica,
)


from . import _helpers  # noqa: E402

logger = logging.getLogger(__name__)


def _check_skm_permission(request, code: str) -> bool:
    """Permesso canonico Skill Matrix MOD.187 (governabile in /admin-portale/acl-canonico/).

    Bypass per superuser/admin legacy; altrimenti richiede il grant del ruolo sul
    ``code`` canonico (``anagrafica.skillmatrix.view`` / ``.manage``). Allinea la
    guardia in-view alla decisione del middleware ACL canonico, così ciò che si
    imposta in ACL canonico governa davvero l'accesso (in dev/test il middleware è
    disattivo: qui resta l'unico controllo).
    """
    from core.acl_v2 import evaluate_permission_code_access
    try:
        legacy_user = get_legacy_user(request.user)
    except Exception:
        legacy_user = None
    return bool(evaluate_permission_code_access(
        permission_code=code, legacy_user=legacy_user, django_user=request.user,
    ).get("allowed"))


# ---------------------------------------------------------------------------
# Qualifiche — gestione catalogo + panoramica scadenze
# ---------------------------------------------------------------------------

@login_required
def qualifiche_list(request):
    from django.utils import timezone as tz

    legacy_user = get_legacy_user(request.user)
    is_admin = _helpers._is_anagrafica_admin(request)

    # Catalogo unico, viste filtrate per categoria: la pagina è la "casa" delle
    # qualifiche (modulo Formazione) ma può aprirsi già filtrata (es. Salute e
    # Sicurezza → ?categoria=SICUREZZA).
    # Pseudo-categoria virtuale per i Processi qualificati MOD.128: NON è una choice
    # del modello (riusa i ProcessoQualificato caricati più sotto), quindi vive solo
    # come voce di tab + flag di visibilità. Nessuna migrazione (stream 3).
    CAT_PROCESSI, LBL_PROCESSI = "PROCESSI", "Processi qualificati"
    valid_cats = {c for c, _ in TipoQualifica.CATEGORIA_CHOICES} | {CAT_PROCESSI}
    cat_filter = (request.GET.get("categoria") or "").strip().upper()
    if cat_filter not in valid_cats:
        cat_filter = ""

    tipi_qs = TipoQualifica.objects.all()
    # ?attivi=1: solo i tipi attivi (tessera «Tipi a catalogo» del cruscotto).
    solo_attivi = request.GET.get("attivi") == "1"
    if solo_attivi:
        tipi_qs = tipi_qs.filter(is_active=True)
    tipi = list(
        tipi_qs.annotate(n_assegnazioni=Count("assegnazioni"))
        .prefetch_related("corsi")  # corso(i) che rilasciano la qualifica (Step 3)
        .order_by("categoria", "nome")
    )

    oggi = tz.localdate()

    from ..durate_normative import MESI_AGGIORNAMENTO as _M

    # Durate dalla tabella unica (preposto 24, RLS 12: prima qui 60, contro l'import ASR).
    tipi_suggeriti = [
        ("Patentino carrellista", "PROFESSIONALE", _M["carrellista"]),
        ("Primo soccorso", "SICUREZZA", _M["primo_soccorso"]),
        ("Addetto antincendio (livello 1)", "SICUREZZA", _M["antincendio"]),
        ("Addetto antincendio (livello 2)", "SICUREZZA", _M["antincendio"]),
        ("Addetto antincendio (livello 3)", "SICUREZZA", _M["antincendio"]),
        ("RSPP", "SICUREZZA", _M["rspp"]),
        ("RLS", "SICUREZZA", _M["rls"]),
        ("Preposto sicurezza", "SICUREZZA", _M["preposto"]),
        ("Uso DPI anticaduta", "SICUREZZA", _M["anticaduta"]),
    ]

    # Raggruppa tipi per categoria
    cat_order_q = [c for c, _ in TipoQualifica.CATEGORIA_CHOICES]
    cat_labels_q = dict(TipoQualifica.CATEGORIA_CHOICES)
    tipi_grouped: list[tuple[str, str, list]] = []
    for cat_code in cat_order_q:
        items = [t for t in tipi if t.categoria == cat_code]
        if items:
            tipi_grouped.append((cat_code, cat_labels_q[cat_code], items))

    # Barra tab "Tutte + categorie" con conteggi (sempre su tutto il catalogo).
    tabs = [("", "Tutte", len(tipi))]
    for cat_code in cat_order_q:
        tabs.append((cat_code, cat_labels_q[cat_code],
                     sum(1 for t in tipi if t.categoria == cat_code)))

    # Vista filtrata: restringe i gruppi alla categoria selezionata (le scadenze sono nello scadenzario).
    if cat_filter:
        tipi_grouped = [g for g in tipi_grouped if g[0] == cat_filter]

    # Processi qualificati MOD.128 (modulo additivo, fail-safe): mostrati nel
    # catalogo come famiglia a sé, così si vedono nella sezione Qualifiche.
    processi_qualificati = []
    try:
        from ..models_mpq import ProcessoQualificato as _PQ
        processi_qualificati = list(
            _PQ.objects.select_related("cliente")
            .annotate(n_abil=Count("abilitazioni", distinct=True))
            .order_by("cliente__nome", "nome")
        )
    except Exception:
        processi_qualificati = []

    # Chip virtuale "Processi qualificati": voce di tab (con conteggio MOD.128) +
    # flag di visibilità. `mostra_processi` regge la sezione MOD.128 (Tutte + filtro
    # PROCESSI); `solo_processi` nasconde il catalogo tipi quando si filtra su PROCESSI.
    # Con cat_filter == "PROCESSI" il blocco `if cat_filter:` ha già svuotato
    # tipi_grouped e scadenze (nessun gruppo/scadenza ha quella categoria).
    tabs.append((CAT_PROCESSI, LBL_PROCESSI, len(processi_qualificati)))
    mostra_processi = cat_filter in ("", CAT_PROCESSI)
    solo_processi = cat_filter == CAT_PROCESSI

    from ..services.formazione_qualifiche import da_allineare
    return render(request, "anagrafica/pages/qualifiche_list.html", {
        "n_da_allineare": len(da_allineare()) if is_admin else 0,
        "tipi": tipi,
        "tipi_grouped": tipi_grouped,
        "processi_qualificati": processi_qualificati,
        "mostra_processi": mostra_processi,
        "solo_processi": solo_processi,
        "is_admin": is_admin,
        "oggi": oggi,
        "CATEGORIA_CHOICES": TipoQualifica.CATEGORIA_CHOICES,
        "tipi_suggeriti": tipi_suggeriti,
        "tabs": tabs,
        "active_categoria": cat_filter,
        "active_categoria_label": LBL_PROCESSI if cat_filter == CAT_PROCESSI else cat_labels_q.get(cat_filter, ""),
        "is_safety_view": cat_filter == TipoQualifica.CAT_SICUREZZA,
    })


def _classifica_scadenza_qualifica(data_scadenza, oggi, soglia_30, soglia_60):
    """Stato RAG di una qualifica in base alla scadenza. Fonte unica per
    cruscotto e scadenzario dedicato (coerente con matrice/scadenzario unificato)."""
    if data_scadenza is None:
        return ("permanente", "Permanente")
    if data_scadenza < oggi:
        return ("scaduta", "Scaduta")
    if data_scadenza <= soglia_30:
        return ("s30", "In scadenza ≤30gg")
    if data_scadenza <= soglia_60:
        return ("s60", f"In scadenza ≤{GIORNI_PREAVVISO}gg")
    return ("valida", "Valida")


NON_RICHIESTA = ("non_richiesta", "Non richiesta oggi")


def _stato_qualifica(q, oggi, soglia_30, soglia_60, serve):
    """Come ``_classifica_scadenza_qualifica``, ma scaduta/in scadenza di una qualifica che la
    persona non deve più avere (``requisiti.qualifica_da_seguire``) diventa «Non richiesta oggi»:
    storico, senza allarme e senza «Rinnova»."""
    blocco = q.blocco(oggi)
    if blocco is not None:  # revocata o sospesa: non vale, come una scaduta
        if not serve(q.legacy_anagrafica_id, q.tipo_id):
            return NON_RICHIESTA
        return "scaduta", "Revocata" if blocco[0] == "REVOCATA" else "Sospesa"
    codice, etichetta = _classifica_scadenza_qualifica(q.data_scadenza, oggi, soglia_30, soglia_60)
    if codice in ("scaduta", "s30", "s60") and not serve(q.legacy_anagrafica_id, q.tipo_id):
        return NON_RICHIESTA
    return codice, etichetta


def _aggiungi_motivi_non_richiesta(voci: list[dict], oggi) -> None:
    """``v["motivo"]`` per le voci «Non richiesta oggi»: cessato, tipo senza regola o ruolo lasciato."""
    coppie = {(v["legacy_id"], v["tipo_id"]) for v in voci if v.get("stato") == NON_RICHIESTA[0]}
    if not coppie:
        return
    from ..services.qualifiche_quadro import motivo_non_richiesta

    motivi = motivo_non_richiesta(coppie, oggi=oggi)
    for v in voci:
        if v.get("stato") == NON_RICHIESTA[0]:
            v["motivo"] = motivi.get((v["legacy_id"], v["tipo_id"]))


def _testo_motivo(motivo) -> str:
    if not motivo:
        return ""
    return motivo["etichetta"] + (f" · {motivo['dettaglio']}" if motivo.get("dettaglio") else "")


def _stato_nel_filtro(codice, filtro_stato) -> bool:
    """Le «non richieste» escono da scadute/in scadenza e hanno un filtro loro."""
    if filtro_stato == "non_richiesta":
        return codice == NON_RICHIESTA[0]
    if codice == NON_RICHIESTA[0]:
        return filtro_stato == "tutte"
    return True


def _qualifica_nel_perimetro(request):
    """Funzione che dice se una qualifica conta: stessa regola per cruscotto, scadenzario ed export.

    Solo la qualifica corrente per persona e tipo, senza i cessati, nell'ambito del ruolo.
    """
    from ..services.requisiti import id_qualifiche_correnti

    correnti = id_qualifiche_correnti()
    cessati = _helpers._mai_candidati_ids()
    visibili = None
    if _helpers._ruoli_attivi():
        from .dipendenti import _schede_visibili

        visibili = _schede_visibili(request)

    def conta(q) -> bool:
        return (q.pk in correnti and q.legacy_anagrafica_id not in cessati
                and (visibili is None or q.legacy_anagrafica_id in visibili))
    return conta


@login_required
def qualifiche_dashboard(request):
    """Cruscotto Qualifiche & Certificazioni — vista trasversale di sola lettura.

    AGGREGA (non duplica) i tre modelli sorgente — ``TipoQualifica``,
    ``DipendenteQualifica``, ``QualificaSessione`` — le stesse fonti usate da
    Formazione, ``matrice_competenze``, ``conformita_report`` e dalla scheda
    dipendente: qualsiasi rilascio/rinnovo fatto altrove si riflette qui.

    Le scadenze (promemoria email) restano gestite dal modulo automazioni
    (report settimanale + pacchetto ``au12``): il cruscotto le mostra e linka
    alla loro configurazione, non le ridefinisce.
    """
    from datetime import timedelta
    from collections import OrderedDict
    from django.utils import timezone as _tz

    oggi = _tz.localdate()
    soglia_30 = oggi + timedelta(days=GIORNI_URGENTE)
    soglia_60 = oggi + timedelta(days=GIORNI_PREAVVISO)
    is_admin = _helpers._is_anagrafica_admin(request)

    tipi_attivi = TipoQualifica.objects.filter(is_active=True).count()

    # Stesse righe di dashboard HR e scadenzario: solo la qualifica corrente per
    # persona e tipo (non quelle superate da un rinnovo), senza i cessati e
    # nell'ambito del ruolo. Prima si contava tutto: «scadute» 40 qui, 12 altrove.
    from ..reportistica.dati import filtra_in
    from ..services import centro_filtro
    from ..services.requisiti import id_qualifiche_correnti

    filtro_centro = centro_filtro.leggi(request)
    conta = _qualifica_nel_perimetro(request)
    quals = [
        q for q in filtra_in(DipendenteQualifica.objects.select_related("tipo"), "pk", id_qualifiche_correnti())
        if conta(q) and filtro_centro.contiene(q.legacy_anagrafica_id)
    ]
    from ..services.requisiti import qualifica_da_seguire

    serve = qualifica_da_seguire(oggi, {q.legacy_anagrafica_id for q in quals})
    n_valide = n_scadute = n_s30 = n_s60 = n_permanenti = n_non_richieste = 0
    # Stessi numeri di «Qualifiche da verificare» (prova = documento della qualifica o attestato del corso).
    from ..services import qualifiche_verifica as _verifica

    aperte = [q for q in quals if not q.verificata and q.revocata_il is None]
    n_da_verificare = len(aperte)
    n_con_evidenza = sum(1 for p in _verifica.prove(aperte).values() if p["tipo"] == _verifica.DOCUMENTO)
    dipendenti_ids: set[int] = set()
    cat_labels = dict(TipoQualifica.CATEGORIA_CHOICES)
    dist_cat = {c: 0 for c, _ in TipoQualifica.CATEGORIA_CHOICES}

    # Timeline scadenze prossimi 12 mesi
    buckets: "OrderedDict[tuple[int, int], int]" = OrderedDict()
    yy, mm = oggi.year, oggi.month
    for _ in range(12):
        buckets[(yy, mm)] = 0
        mm += 1
        if mm > 12:
            mm, yy = 1, yy + 1
    primo_del_mese = oggi.replace(day=1)

    for q in quals:
        dipendenti_ids.add(q.legacy_anagrafica_id)
        if q.tipo.categoria in dist_cat:
            dist_cat[q.tipo.categoria] += 1
        d = q.scadenza_utile(oggi)  # revocata/sospesa = scaduta
        if d is None:
            n_permanenti += 1
            n_valide += 1
        elif d <= soglia_60 and not serve(q.legacy_anagrafica_id, q.tipo_id):
            n_non_richieste += 1  # ruolo lasciato: storico, fuori da scadute e in scadenza
        elif d < oggi:
            n_scadute += 1
        elif d <= soglia_30:
            n_s30 += 1
        elif d <= soglia_60:
            n_s60 += 1
        else:
            n_valide += 1
        if d and d >= primo_del_mese and (d.year, d.month) in buckets:
            buckets[(d.year, d.month)] += 1

    mesi_abbr = ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"]
    max_n = max(buckets.values()) if buckets else 0
    timeline = [
        {"label": f"{mesi_abbr[m - 1]} {str(y)[2:]}", "n": n,
         "pct": int(round(n / max_n * 100)) if max_n else 0}
        for (y, m), n in buckets.items()
    ]

    distribuzione = [
        {"code": c, "label": cat_labels[c], "n": dist_cat[c]}
        for c, _ in TipoQualifica.CATEGORIA_CHOICES if dist_cat[c]
    ]

    # Top scadenze urgenti (scadute + ≤90gg)
    nomi = _helpers._build_nomi_map()
    urgenti = sorted(
        (q for q in quals if q.data_scadenza is not None and q.data_scadenza <= soglia_60
         and serve(q.legacy_anagrafica_id, q.tipo_id)),
        key=lambda q: q.data_scadenza,
    )[:15]
    scadenze_urgenti = []
    for q in urgenti:
        stato_code, stato_label = _classifica_scadenza_qualifica(q.data_scadenza, oggi, soglia_30, soglia_60)
        scadenze_urgenti.append({
            "legacy_id": q.legacy_anagrafica_id,
            "dipendente": nomi.get(q.legacy_anagrafica_id, f"#{q.legacy_anagrafica_id}"),
            "tipo_id": q.tipo_id,
            "tipo_nome": q.tipo.nome,
            "categoria": q.tipo.get_categoria_display(),
            "data_scadenza": q.data_scadenza,
            "giorni": (q.data_scadenza - oggi).days,
            "stato": stato_code,
            "stato_label": stato_label,
        })

    # Prossime sessioni di rilascio/rinnovo collettivo
    prossime_sessioni = list(
        QualificaSessione.objects.select_related("tipo")
        .filter(data_conseguimento__gte=oggi)
        .order_by("data_conseguimento")[:8]
    )

    # MOD.128 — riepilogo processi qualificati (modulo additivo, fail-safe).
    mpq = None
    try:
        from ..models_mpq import ProcessoQualificato as _PQ
        _procs = list(_PQ.objects.all())
        _mpq_scaduti = _mpq_scad60 = 0
        for _p in _procs:
            _se = _p.scadenza_effettiva
            if _se is None:
                continue
            if _se < oggi:
                _mpq_scaduti += 1
            elif _se <= soglia_60:
                _mpq_scad60 += 1
        mpq = {
            "n": len(_procs),
            "attivi": sum(1 for _p in _procs if _p.stato == "ATTIVO"),
            "scaduti": _mpq_scaduti,
            "in_scadenza": _mpq_scad60,
        }
    except Exception:
        mpq = None

    # Stile C: una scheda per tipo di qualifica (stessa classificazione dei KPI).
    from ..services import sezioni_c
    prossime_per_tipo: dict[int, QualificaSessione] = {}
    for s in sorted(prossime_sessioni, key=lambda s: s.data_conseguimento):
        prossime_per_tipo.setdefault(s.tipo_id, s)
    schede = sezioni_c.schede_qualifiche(
        quals, oggi=oggi, soglia_30=soglia_30, soglia_60=soglia_60, prossime_per_tipo=prossime_per_tipo,
        suffisso=filtro_centro.suffisso, serve=serve,
    )
    presenti = {s["tags"] for s in schede}
    copertura_qualifiche = sezioni_c.griglia(
        id="fmd-qualifiche", titolo="Qualifiche per tipo", icona="i-cap",
        aside="Persone abilitate per tipo · clic per lo scadenzario del tipo",
        schede=schede,
        filtri=[("", f"Tutte · {len(quals)}")] + [
            (c, f"{cat_labels[c]} · {dist_cat[c]}") for c, _ in TipoQualifica.CATEGORIA_CHOICES
            if sezioni_c.tag_slug(c) in presenti
        ],
        etichetta_filtri="Filtra per categoria",
        ordini=[("gap", "Prima le più scoperte"), ("az", "A–Z")],
        legenda=[("ok", "valide"), ("s90", f"≤{GIORNI_PREAVVISO}gg"), ("s30", f"≤{GIORNI_URGENTE}gg"), ("ko", "scadute")],
        vuoto_titolo="Nessuna qualifica registrata",
        vuoto_testo="Le schede compaiono quando si assegna una qualifica a un dipendente.",
    )
    aree = sezioni_c.aree_visibili(request, [
        sezioni_c.Area("anagrafica:qualifiche_list", "Catalogo qualifiche", "Tipi · categorie · validità", icona="i-cap"),
        sezioni_c.Area("anagrafica:qualifiche_scadenzario", "Scadenzario qualifiche", f"Scadute · ≤{GIORNI_URGENTE}gg · ≤{GIORNI_PREAVVISO}gg · export", icona="i-alarm"),
        sezioni_c.Area("anagrafica:matrice_competenze", "Matrice qualifiche", "Dipendenti × abilitazioni (ISO 45001)", icona="i-grid"),
        sezioni_c.Area("anagrafica:qualifica_sessioni_list", "Sessioni di rinnovo", "Rilascio/rinnovo collettivo", icona="i-calendar"),
        sezioni_c.Area("anagrafica:mpq_cruscotto", "Processi qualificati (MOD.128)", "Processi speciali · abilitati per ruolo · doppia scadenza", icona="i-clipboard"),
        sezioni_c.Area("anagrafica:conformita_report", "Conformità / idoneità", "Gap qualifiche obbligatorie per mansione", icona="i-shield"),
        sezioni_c.Area("automazioni:automazioni_settings", "Promemoria scadenze", "Report email settimanale (modulo automazioni)", icona="i-gear"),
    ])

    return render(request, "anagrafica/pages/qualifiche_dashboard.html", {
        "filtro_centro": filtro_centro,
        "oggi": oggi,
        "is_admin": is_admin,
        "copertura_qualifiche": copertura_qualifiche,
        "aree": aree,
        "mpq": mpq,
        "tipi_attivi": tipi_attivi,
        "tot_assegnazioni": len(quals),
        "dipendenti_con_qualifica": len(dipendenti_ids),
        "n_valide": n_valide,
        "n_scadute": n_scadute,
        "n_in_scadenza": n_s30 + n_s60,
        "n_s30": n_s30,
        "n_permanenti": n_permanenti,
        "n_non_richieste": n_non_richieste,
        "n_con_evidenza": n_con_evidenza,
        "n_da_verificare": n_da_verificare,
        "distribuzione": distribuzione,
        "timeline": timeline,
        "scadenze_urgenti": scadenze_urgenti,
        "prossime_sessioni": prossime_sessioni,
    })


def _raggruppa_voci_per_tipo(voci, *, tipo_of, scaduta_of, giorni_of):
    """Raggruppa voci di scadenzario per «tipo» (vista a gruppi espandibili).

    Generico: ``tipo_of``/``scaduta_of``/``giorni_of`` estraggono da ogni voce
    il nome-tipo, il flag «scaduta» e i giorni residui. Ordina le voci coi più
    urgenti in cima e i gruppi con scadute per primi. Riusato dagli scadenzari
    qualifiche e skill-matrix (lo scadenzario anagrafica ha il proprio helper).
    """
    from collections import OrderedDict

    buckets = OrderedDict()
    for v in voci:
        buckets.setdefault(tipo_of(v) or "—", []).append(v)
    gruppi = []
    for tipo_nome, gv in buckets.items():
        gv_sorted = sorted(gv, key=lambda x: (not scaduta_of(x), giorni_of(x)))
        n_scadute = sum(1 for x in gv if scaduta_of(x))
        worst = min((giorni_of(x) for x in gv), default=99999)
        gruppi.append({
            "tipo_nome": tipo_nome,
            "voci": gv_sorted,
            "n_totale": len(gv),
            "n_scadute": n_scadute,
            "worst_giorni": worst,
            "has_scadute": n_scadute > 0,
        })
    gruppi.sort(key=lambda g: (not g["has_scadute"], g["worst_giorni"], str(g["tipo_nome"]).lower()))
    return gruppi


FONTI_SCADENZARIO = {"qualifiche": "Qualifica", "mod128": "Certificazione MOD.128", "mod187": "Rivalutazione MOD.187"}


def _scadenze_certificati(request, *, oggi, soglia_30, soglia_60, filtro_stato, fonti, ammessa, dip_map, nomi):
    """Voci dello scadenzario qualifiche che vengono da MOD.128 e MOD.187 (stesse chiavi delle qualifiche)."""
    from core.middleware import acl_allows_path

    def apre(nome_url):
        try:
            return bool(acl_allows_path(reverse(nome_url), django_user=request.user,
                                        legacy_user=getattr(request, "legacy_user", None), request=None))
        except Exception:  # noqa: BLE001 - nel dubbio la fonte resta fuori
            return False

    def nel_filtro(scadenza):
        if filtro_stato == "tutte":
            return True
        if scadenza is None:
            return filtro_stato == "valide"
        if filtro_stato == "scaduta":
            return scadenza < oggi
        if filtro_stato == "30":
            return oggi <= scadenza <= soglia_30
        if filtro_stato == "60":
            return oggi <= scadenza <= soglia_60
        if filtro_stato == "valide":
            return scadenza > soglia_60
        return scadenza <= soglia_60

    def voce(lid, fonte, gruppo, categoria, scadenza, url, azione, numero="", livello="", ente=""):
        codice, etichetta = _classifica_scadenza_qualifica(scadenza, oggi, soglia_30, soglia_60)
        return {"legacy_id": lid, "dipendente": nomi.get(lid, f"#{lid}"),
                "reparto": str(dip_map.get(lid, {}).get("reparto") or "").strip(), "tipo_nome": gruppo,
                "tipo_id": None, "categoria": categoria, "numero": numero, "livello": livello, "ente": ente,
                "data_conseguimento": None, "data_scadenza": scadenza,
                "giorni": (scadenza - oggi).days if scadenza else None, "stato": codice, "stato_label": etichetta,
                "ha_evidenza": False, "verificata": False, "note": "", "fonte": fonte, "url": url, "azione": azione}

    out = []
    if "mod128" in fonti and apre("anagrafica:mpq_cruscotto"):
        try:
            from ..models_mpq import CertificazioneIndividuale
            for c in (CertificazioneIndividuale.objects.filter(stato="ATTIVA", abilitazione__legacy_anagrafica_id__isnull=False)
                      .select_related("abilitazione__processo", "ente_certificatore")):
                lid = c.abilitazione.legacy_anagrafica_id
                if not ammessa(lid) or not nel_filtro(c.data_scadenza):
                    continue
                out.append(voce(lid, "mod128", f"{c.abilitazione.processo.nome} · {c.schema}".strip(" ·"),
                                "Certificazione MOD.128", c.data_scadenza,
                                reverse("anagrafica:mpq_processo_detail", args=[c.abilitazione.processo_id]),
                                "Apri il processo", numero=c.numero, livello=c.livello,
                                ente=str(c.ente_certificatore or "")))
        except Exception:  # noqa: BLE001 - modulo non migrato (dev)
            logger.warning("Scadenzario qualifiche: certificazioni MOD.128 non lette", exc_info=True)
    if "mod187" in fonti and apre("anagrafica:skill_matrix_macchina"):
        from ..models import AbilitazioneMacchina
        url_skm = reverse("anagrafica:skill_matrix_macchina")
        for ab in (AbilitazioneMacchina.objects.filter(in_lista=True, prossima_revisione__isnull=False,
                                                       competenza__isnull=False).select_related("competenza")):
            lid = ab.legacy_anagrafica_id
            if not ammessa(lid) or not nel_filtro(ab.prossima_revisione):
                continue
            out.append(voce(lid, "mod187", f"Skill Matrix · {ab.competenza.nome}", "Rivalutazione MOD.187",
                            ab.prossima_revisione, f"{url_skm}?apri={lid}-{ab.competenza_id}#sm-matrice", "Rivaluta",
                            livello=ab.livello or ""))
    return out


@login_required
def qualifiche_scadenzario(request):
    """Scadenzario dedicato alle sole qualifiche/certificazioni.

    È lo ``scadenzario`` unificato ristretto alle qualifiche, ma più ricco:
    filtri per stato / categoria / reparto / tipo ed export CSV. Legge le stesse
    ``DipendenteQualifica`` di tutto il resto: nessun dato duplicato.

    Dal 30/11/2026 è lo scadenzario di qualifiche **e certificati**: aggiunge le
    certificazioni individuali dei processi MOD.128 e le rivalutazioni della Skill
    Matrix MOD.187 (``?fonte=qualifiche|mod128|mod187``), ciascuna con il link dove si
    rinnova; le due fonti in più compaiono solo a chi può aprire le loro pagine e
    restano fuori quando si filtra per categoria o tipo di qualifica.
    """
    from datetime import timedelta
    from django.utils import timezone as _tz

    oggi = _tz.localdate()
    soglia_30 = oggi + timedelta(days=GIORNI_URGENTE)
    soglia_60 = oggi + timedelta(days=GIORNI_PREAVVISO)

    filtro_stato = (request.GET.get("stato") or "").strip()      # scaduta/30/60/valide/tutte/""
    filtro_cat = (request.GET.get("categoria") or "").strip().upper()
    filtro_reparto = (request.GET.get("reparto") or "").strip()
    filtro_tipo = (request.GET.get("tipo") or "").strip()
    # ?verifica=da_fare: evidenza caricata ma non ancora verificata da HR (tessera
    # «Da verificare» del cruscotto, stessa condizione).
    filtro_verifica = (request.GET.get("verifica") or "").strip()
    if filtro_verifica != "da_fare":
        filtro_verifica = ""
    export_csv = request.GET.get("format") == "csv"
    filtro_fonte = (request.GET.get("fonte") or "").strip()
    if filtro_fonte not in ("qualifiche", "mod128", "mod187"):
        filtro_fonte = ""
    valid_cats = {c for c, _ in TipoQualifica.CATEGORIA_CHOICES}
    if filtro_cat not in valid_cats:
        filtro_cat = ""
    from ..services import centro_filtro

    filtro_centro = centro_filtro.leggi(request)
    conta = _qualifica_nel_perimetro(request)

    dip_rows = fetch_anagrafica_rows(deduplicate=True)
    dip_map = {int(r["id"]): r for r in dip_rows if r.get("id")}

    qs = DipendenteQualifica.objects.select_related("tipo")
    if filtro_cat:
        qs = qs.filter(tipo__categoria=filtro_cat)
    if filtro_tipo.isdigit():
        qs = qs.filter(tipo_id=int(filtro_tipo))

    # Filtro stato lato DB
    if filtro_stato == "scaduta":
        qs = qs.filter(data_scadenza__isnull=False, data_scadenza__lt=oggi)
    elif filtro_stato == "30":
        qs = qs.filter(data_scadenza__gte=oggi, data_scadenza__lte=soglia_30)
    elif filtro_stato == "60":
        qs = qs.filter(data_scadenza__gte=oggi, data_scadenza__lte=soglia_60)
    elif filtro_stato == "valide":
        qs = qs.filter(Q(data_scadenza__isnull=True) | Q(data_scadenza__gt=soglia_60))
    elif filtro_stato == "tutte":
        pass
    else:  # default: tutto ciò che richiede attenzione (scadute + ≤90gg); anche «non richieste»
        qs = qs.filter(data_scadenza__isnull=False, data_scadenza__lte=soglia_60)

    qs = qs.order_by("data_scadenza", "tipo__nome")

    from ..services.requisiti import qualifica_da_seguire

    serve = qualifica_da_seguire(oggi)
    nomi = _helpers._build_nomi_map()
    voci: list[dict] = []
    counts = {"scaduta": 0, "s30": 0, "s60": 0, "valida": 0, "permanente": 0, "non_richiesta": 0}
    for q in (qs if filtro_fonte in ("", "qualifiche") else ()):
        if not conta(q) or not filtro_centro.contiene(q.legacy_anagrafica_id):
            continue
        stato_code, stato_label = _stato_qualifica(q, oggi, soglia_30, soglia_60, serve)
        if stato_code == NON_RICHIESTA[0]:
            counts[stato_code] += 1  # contate a parte anche quando il filtro le nasconde
        if not _stato_nel_filtro(stato_code, filtro_stato):
            continue
        if filtro_verifica and not (q.documento and not q.verificata):
            continue
        dip = dip_map.get(q.legacy_anagrafica_id, {})
        reparto = str(dip.get("reparto") or "").strip()
        if filtro_reparto and reparto.casefold() != filtro_reparto.casefold():
            continue
        if stato_code != NON_RICHIESTA[0]:
            counts[stato_code] = counts.get(stato_code, 0) + 1
        voci.append({
            "legacy_id": q.legacy_anagrafica_id,
            "dipendente": nomi.get(q.legacy_anagrafica_id, f"#{q.legacy_anagrafica_id}"),
            "reparto": reparto,
            "tipo_nome": q.tipo.nome,
            "tipo_id": q.tipo_id,
            "categoria": q.tipo.get_categoria_display(),
            "numero": q.numero,
            "livello": q.livello,
            "ente": q.ente,
            "data_conseguimento": q.data_conseguimento,
            "data_scadenza": q.data_scadenza,
            "giorni": (q.data_scadenza - oggi).days if q.data_scadenza else None,
            "stato": stato_code,
            "stato_label": stato_label,
            "ha_evidenza": bool(q.documento),
            "verificata": q.verificata,
            "note": q.note,
            "fonte": "qualifiche",
        })

    _aggiungi_motivi_non_richiesta(voci, oggi)

    altre = _scadenze_certificati(
        request, oggi=oggi, soglia_30=soglia_30, soglia_60=soglia_60, filtro_stato=filtro_stato,
        fonti=({filtro_fonte} if filtro_fonte else {"mod128", "mod187"}) - {"qualifiche"},
        ammessa=lambda lid: (filtro_centro.contiene(lid) and (
            not filtro_reparto
            or str(dip_map.get(lid, {}).get("reparto") or "").strip().casefold() == filtro_reparto.casefold())),
        dip_map=dip_map, nomi=nomi,
    ) if not (filtro_cat or filtro_tipo or filtro_verifica or filtro_stato == "non_richiesta") else []
    for v in altre:
        counts[v["stato"]] = counts.get(v["stato"], 0) + 1
    voci.extend(altre)
    voci.sort(key=lambda v: (v["data_scadenza"] is None, v["data_scadenza"] or oggi, v["tipo_nome"]))
    for v in voci:
        v["fonte_label"] = FONTI_SCADENZARIO[v["fonte"]]
    fonti_scelte = [(k, et, sum(1 for v in voci if v["fonte"] == k)) for k, et in FONTI_SCADENZARIO.items()]

    if export_csv:
        resp = HttpResponse(content_type=CSV_CONTENT_TYPE)
        resp["Content-Disposition"] = 'attachment; filename="scadenzario_qualifiche.csv"'
        resp.write(BOM)  # una volta sola: Excel riconosce l'UTF-8
        writer = safe_csv_writer(resp, delimiter=";")
        centri = centro_filtro.centro_per_persona()
        writer.writerow(["Dipendente", "Reparto", "Centro di costo", "Fonte", "Qualifica", "Categoria", "N°", "Livello",
                         "Ente", "Conseguimento", "Scadenza", "Giorni", "Stato", "Perché non richiesta",
                         "Evidenza", "Verificata"])
        for v in voci:
            writer.writerow([
                v["dipendente"], v["reparto"], centri.get(v["legacy_id"], ""), FONTI_SCADENZARIO[v["fonte"]],
                v["tipo_nome"], v["categoria"],
                v["numero"], v["livello"], v["ente"],
                v["data_conseguimento"].strftime("%d/%m/%Y") if v["data_conseguimento"] else "",
                v["data_scadenza"].strftime("%d/%m/%Y") if v["data_scadenza"] else "",
                v["giorni"] if v["giorni"] is not None else "",
                v["stato_label"],
                _testo_motivo(v.get("motivo")),
                "Sì" if v["ha_evidenza"] else "No",
                "Sì" if v["verificata"] else "No",
            ])
        return resp

    reparti = sorted({str(r.get("reparto") or "").strip() for r in dip_rows if str(r.get("reparto") or "").strip()})
    tipi_opts = list(TipoQualifica.objects.order_by("categoria", "nome").values("id", "nome"))

    gruppi = _raggruppa_voci_per_tipo(
        voci,
        tipo_of=lambda v: v["tipo_nome"],
        scaduta_of=lambda v: v["stato"] == "scaduta",
        giorni_of=lambda v: v["giorni"] if v["giorni"] is not None else 99999,
    )

    from ..services.qualifiche_quadro import tipi_senza_regola

    return render(request, "anagrafica/pages/qualifiche_scadenzario.html", {
        "tipi_senza_regola": tipi_senza_regola() if counts.get("non_richiesta") else [],
        "puo_regole": _helpers._is_anagrafica_admin(request),
        "filtro_centro": filtro_centro,
        "oggi": oggi,
        "voci": voci,
        "gruppi": gruppi,
        "counts": counts,
        "totale": len(voci),
        "filtro_stato": filtro_stato,
        "filtro_categoria": filtro_cat,
        "filtro_reparto": filtro_reparto,
        "filtro_tipo": filtro_tipo,
        "filtro_verifica": filtro_verifica,
        "filtro_fonte": filtro_fonte,
        "fonti_scelte": fonti_scelte,
        "reparti": reparti,
        "tipi_opts": tipi_opts,
        "CATEGORIA_CHOICES": TipoQualifica.CATEGORIA_CHOICES,
    })


@login_required
def tipo_qualifica_detail(request, tipo_id: int):
    """Dettaglio di una singola qualifica/abilitazione: chi la possiede (con
    stato), corsi collegati, sessioni di rinnovo, e la formazione collegata
    (sessioni corso, lezioni, attestati/completamenti) — modello qualifica àncora.
    """
    from datetime import timedelta
    from django.utils import timezone as _tz
    from ..models_formazione import TrainingSession, TrainingEmployeeRecord, TrainingLesson

    tipo = get_object_or_404(TipoQualifica, pk=tipo_id)
    is_admin = _helpers._qualifiche_can_edit(request)
    oggi = _tz.localdate()
    soglia = oggi + timedelta(days=GIORNI_PREAVVISO)

    corsi = list(tipo.corsi.select_related("piano").order_by("titolo"))
    corso_ids = [c.id for c in corsi]

    nomi = _helpers._build_nomi_map()
    ordine = _helpers._build_ordine_map()
    holders: list[dict] = []
    n_scaduti = n_scadenza = 0
    # Stessa regola di cruscotto e scadenzario (il riquadro «Scaduti» porta lì):
    # solo la qualifica corrente per persona, senza cessati, nell'ambito del ruolo.
    conta = _qualifica_nel_perimetro(request)
    from ..services.requisiti import qualifica_da_seguire

    serve = qualifica_da_seguire(oggi)
    for q in (DipendenteQualifica.objects.filter(tipo=tipo)
              .select_related("record_formazione", "record_formazione__corso", "sessione")
              .order_by("data_scadenza", "id")):
        if not conta(q):
            continue
        if q.data_scadenza is None:
            stato = "valida"
        elif q.data_scadenza <= soglia and not serve(q.legacy_anagrafica_id, q.tipo_id):
            stato = "non_richiesta"  # ruolo lasciato: storico, non conta tra scaduti e in scadenza
        elif q.data_scadenza < oggi:
            stato = "scaduta"; n_scaduti += 1
        elif q.data_scadenza <= soglia:
            stato = "in_scadenza"; n_scadenza += 1
        else:
            stato = "valida"
        holders.append({
            "q": q, "stato": stato, "motivo": None,
            "nome": nomi.get(q.legacy_anagrafica_id, f"#{q.legacy_anagrafica_id}"),
        })
    _nr = {(h["q"].legacy_anagrafica_id, tipo.pk) for h in holders if h["stato"] == "non_richiesta"}
    if _nr:
        from ..services.qualifiche_quadro import motivo_non_richiesta

        _motivi = motivo_non_richiesta(_nr, oggi=oggi)
        for h in holders:
            h["motivo"] = _motivi.get((h["q"].legacy_anagrafica_id, tipo.pk))
    _ord = {"scaduta": 0, "in_scadenza": 1, "valida": 2, "non_richiesta": 3}
    holders.sort(key=lambda h: (
        _ord.get(h["stato"], 9),
        ordine.get(h["q"].legacy_anagrafica_id, h["nome"]).casefold(),
    ))

    sessioni = list(
        QualificaSessione.objects.filter(tipo=tipo)
        .annotate(n_part=Count("qualifiche")).order_by("-data_conseguimento", "-id")
    )

    corso_sessioni: list = []
    attestati_recenti: list = []
    n_attestati = n_lezioni = 0
    if corso_ids:
        corso_sessioni = list(
            TrainingSession.objects.filter(corso_id__in=corso_ids)
            .select_related("corso")
            .annotate(n_lezioni=Count("lezioni", distinct=True),
                      n_iscritti=Count("iscrizioni", distinct=True))
            .order_by("-data_inizio")[:30]
        )
        n_lezioni = TrainingLesson.objects.filter(sessione__corso_id__in=corso_ids).count()
        rec_qs = (TrainingEmployeeRecord.objects.filter(corso_id__in=corso_ids)
                  .select_related("corso").order_by("-data_completamento", "-id"))
        n_attestati = rec_qs.count()
        for r in rec_qs[:30]:
            attestati_recenti.append({
                "r": r, "nome": nomi.get(r.legacy_anagrafica_id, f"#{r.legacy_anagrafica_id}"),
            })

    from ..services.mpq_persone import processi_che_richiedono
    from ..services.qualifica_mancanti import persone_senza_qualifica

    # «Richiesta a, ma mancante»: in forza, richiesta da processo/mansione/ruolo, senza la
    # qualifica o con la corrente scaduta. Stesso ambito del ruolo dei possessori.
    mancanti = persone_senza_qualifica(tipo, oggi=oggi, nomi=nomi)
    if _helpers._ruoli_attivi():
        from .dipendenti import _schede_visibili

        visibili = _schede_visibili(request)
        if visibili is not None:
            mancanti = [m for m in mancanti if m["legacy_id"] in visibili]

    # «Serve a»: le tre scelte della pagina (ruoli, mansioni di rischio, mezzi) e i corsi base/aggiornamento.
    from ..models import Mansione, RuoloOperativo, RuoloQualifica

    serve_a = {
        "ruoli": list(RuoloQualifica.objects.filter(qualifica=tipo, obbligatoria=True)
                      .select_related("ruolo").order_by("ruolo__nome")),
        "mansioni": list(tipo.mansioni_rischio.order_by("nome")),
        "categorie": list(tipo.categorie_asset.order_by("label")),
    }
    serve_a["vuoto"] = not (serve_a["ruoli"] or serve_a["mansioni"] or serve_a["categorie"] or tipo.mostra_in_presenti)
    scelte = None
    if is_admin:
        from assets.models import AssetCategory

        scelte = {
            "ruoli": list(RuoloOperativo.objects.filter(is_active=True).order_by("nome").values("id", "nome")),
            "mansioni": list(Mansione.objects.filter(is_active=True).order_by("nome").values("id", "nome")),
            "categorie": list(AssetCategory.objects.filter(is_active=True).order_by("label").values("id", "label")),
            "ruoli_sel": {r.ruolo_id for r in serve_a["ruoli"]},
            "mansioni_sel": {m.pk for m in serve_a["mansioni"]},
            "categorie_sel": {c.pk for c in serve_a["categorie"]},
        }

    return render(request, "anagrafica/pages/tipo_qualifica_detail.html", {
        "tipo": tipo,
        "serve_a": serve_a,
        "scelte": scelte,
        "n_valide": len(holders) - n_scaduti - n_scadenza,
        "n_mancanti": sum(1 for m in mancanti if m["stato"] == "mancante"),
        "mancanti": mancanti,
        # Processi qualificati MOD.128 che la chiedono («Cosa serve a una persona»).
        "processi_mpq": processi_che_richiedono(tipo_qualifica=tipo),
        "is_admin": is_admin,
        "corsi": corsi,
        "holders": holders,
        "n_holders": len(holders),
        "n_scaduti": n_scaduti,
        "n_scadenza": n_scadenza,
        "sessioni": sessioni,
        "corso_sessioni": corso_sessioni,
        "attestati_recenti": attestati_recenti,
        "n_attestati": n_attestati,
        "n_lezioni": n_lezioni,
    })


@login_required
@require_POST
def tipo_qualifica_create(request):
    legacy_user = get_legacy_user(request.user)
    if not _helpers._is_anagrafica_admin(request):
        messages.error(request, "Non hai i permessi per creare tipi di qualifica.")
        return _helpers._back_to_caller(request, "anagrafica:qualifiche_list")

    nome = (request.POST.get("nome") or "").strip()[:150]
    if not nome:
        messages.error(request, "Il nome della qualifica è obbligatorio.")
        return _helpers._back_to_caller(request, "anagrafica:qualifiche_list")

    durata_raw = request.POST.get("durata_mesi") or "0"
    try:
        durata_mesi = max(0, int(durata_raw))
    except ValueError:
        durata_mesi = 0

    _, created = TipoQualifica.objects.get_or_create(
        nome__iexact=nome,
        defaults={
            "nome": nome,
            "categoria": (request.POST.get("categoria") or TipoQualifica.CAT_ALTRO).strip()[:20],
            "durata_mesi": durata_mesi,
            "descrizione": (request.POST.get("descrizione") or "").strip(),
        },
    )
    if created:
        messages.success(request, f'Tipo qualifica "{nome}" creato.')
    else:
        messages.warning(request, f'Esiste già un tipo qualifica con il nome "{nome}".')
    return _helpers._back_to_caller(request, "anagrafica:qualifiche_list")


@login_required
@require_POST
def tipo_qualifica_edit(request, tipo_id: int):
    legacy_user = get_legacy_user(request.user)
    if not _helpers._is_anagrafica_admin(request):
        messages.error(request, "Non hai i permessi per modificare tipi di qualifica.")
        return _helpers._back_to_caller(request, "anagrafica:qualifiche_list")

    tipo = get_object_or_404(TipoQualifica, pk=tipo_id)
    nome = (request.POST.get("nome") or "").strip()[:150]
    if not nome:
        messages.error(request, "Il nome della qualifica è obbligatorio.")
        return _helpers._back_to_caller(request, "anagrafica:qualifiche_list")

    durata_raw = request.POST.get("durata_mesi") or "0"
    try:
        durata_mesi = max(0, int(durata_raw))
    except ValueError:
        durata_mesi = 0

    tipo.nome = nome
    tipo.categoria = (request.POST.get("categoria") or TipoQualifica.CAT_ALTRO).strip()[:20]
    tipo.durata_mesi = durata_mesi
    tipo.descrizione = (request.POST.get("descrizione") or "").strip()
    tipo.is_active = request.POST.get("is_active") == "1"
    tipo.save()
    messages.success(request, f'Tipo qualifica "{tipo.nome}" aggiornato.')
    return _helpers._back_to_caller(request, "anagrafica:qualifiche_list")


@login_required
@require_POST
def tipo_qualifica_serve_a(request, tipo_id: int):
    """Salva «Serve a» dell'abilitazione: ruoli, mansioni di rischio, mezzi e bollino in Presenti."""
    from core.audit import log_action

    from ..models import Mansione, RuoloOperativo, RuoloQualifica

    tipo = get_object_or_404(TipoQualifica, pk=tipo_id)
    indietro = redirect(f"{reverse('anagrafica:tipo_qualifica_detail', args=[tipo.pk])}#tq-serve-a")
    if not _helpers._is_anagrafica_admin(request):
        messages.error(request, "Non hai i permessi per modificare le abilitazioni.")
        return indietro

    def _ids(nome: str) -> set[int]:
        return {int(v) for v in request.POST.getlist(nome) if str(v).isdigit()}

    ruoli = set(RuoloOperativo.objects.filter(pk__in=_ids("ruoli")).values_list("pk", flat=True))
    attuali = set(RuoloQualifica.objects.filter(qualifica=tipo).values_list("ruolo_id", flat=True))
    # Il ruolo tolto qui smette di chiederla; quello già presente come «preferenziale» diventa obbligatorio.
    RuoloQualifica.objects.filter(qualifica=tipo).exclude(ruolo_id__in=ruoli).delete()
    RuoloQualifica.objects.filter(qualifica=tipo, ruolo_id__in=ruoli, obbligatoria=False).update(obbligatoria=True)
    for ruolo_id in ruoli - attuali:
        RuoloQualifica.objects.create(ruolo_id=ruolo_id, qualifica=tipo, obbligatoria=True)

    from assets.models import AssetCategory

    tipo.mansioni_rischio.set(Mansione.objects.filter(pk__in=_ids("mansioni")))
    tipo.categorie_asset.set(AssetCategory.objects.filter(pk__in=_ids("categorie")))
    tipo.mostra_in_presenti = request.POST.get("mostra_in_presenti") == "1"
    tipo.save(update_fields=["mostra_in_presenti"])
    log_action(request, "abilitazione_serve_a", "anagrafica",
               {"ruoli": len(ruoli), "mansioni": tipo.mansioni_rischio.count(),
                "categorie": tipo.categorie_asset.count(), "presenti": tipo.mostra_in_presenti}, oggetto=tipo)
    messages.success(request, f"«{tipo.nome}»: salvato a chi serve.")
    return indietro


@login_required
def qualifiche_regole_consigliate(request):
    """Anteprima e applicazione delle regole «Serve a» consigliate per i tipi senza regola (n.53).

    GET: cosa verrebbe creato e quante persone diventano «richieste». POST: lo salva (amministratori).
    """
    from core.audit import log_action

    from ..services import serve_a_consigliate as sac

    if not _helpers._is_anagrafica_admin(request):
        messages.error(request, "Le regole «Serve a» le applica l'amministrazione dell'anagrafica.")
        return redirect("anagrafica:qualifiche_quadro")
    if request.method == "POST":
        esito = sac.applica()
        log_action(request, "abilitazioni_regole_consigliate", "anagrafica",
                   {"tipi": esito["tipi"], "ruoli": esito["ruoli"], "mansioni": esito["mansioni"],
                    "da_completare": len(esito["da_completare"])})
        testo = (f"Regole consigliate applicate a {esito['tipi']} tipi di qualifica: {esito['ruoli']} collegamenti a ruoli, "
                 f"{esito['mansioni']} a mansioni di rischio.")
        if esito["da_completare"]:
            testo += " Da completare a mano: " + ", ".join(esito["da_completare"]) + "."
        messages.success(request, testo)
        return redirect("anagrafica:qualifiche_quadro")
    lista = sac.anteprima()
    return render(request, "anagrafica/pages/qualifiche_regole_consigliate.html", {
        "proposte": lista,
        "applicabili": [p for p in lista if p.applicabile],
        "nuove": sum(p.nuove for p in lista),
        "nuove_da_sistemare": sum(p.nuove_da_sistemare for p in lista),
    })


@login_required
def abilitazioni_persone(request):
    """Abilitazioni per reparto: una riga per persona con quelle che ha e quelle che le servono.

    Stesso calcolo di scheda persona e «Il mio team» (``services/abilitazioni.quadro``); si stampa
    dal browser (un foglio per reparto) e si scarica dal menu Esporta.
    """
    from ..services import abilitazioni

    righe, conta, reparti = _abilitazioni_righe(request)
    gruppi: list[dict] = []
    for r in righe:
        if not gruppi or gruppi[-1]["reparto"] != r["reparto"]:
            gruppi.append({"reparto": r["reparto"], "righe": []})
        gruppi[-1]["righe"].append(r)
    return render(request, "anagrafica/pages/abilitazioni_persone.html", {
        "gruppi": gruppi, "n_persone": len(righe), "conta": conta, "reparti": reparti,
        "filtri": {"reparto": request.GET.get("reparto") or "", "stato": request.GET.get("stato") or "",
                   "tipo": request.GET.get("tipo") or ""},
        "tipi": list(TipoQualifica.objects.filter(is_active=True).order_by("nome").values("id", "nome")),
        "stati": [(k, abilitazioni.ETICHETTE[k]) for k in (abilitazioni.MANCANTE, abilitazioni.SCADUTA,
                                                           abilitazioni.IN_SCADENZA, abilitazioni.VALIDA)],
        "oggi": _oggi(),
    })


def _oggi():
    from django.utils import timezone as _tz

    return _tz.localdate()


def _abilitazioni_righe(request, *, filtra: bool = True):
    """``(righe per persona, conteggi per stato, reparti)`` nell'ambito del ruolo di chi guarda.

    I conteggi sono sulle voci dell'elenco senza il filtro di stato: le tessere aprono lo stesso
    elenco con ``?stato=`` e mostrano tante voci quante ne contano.
    """
    from ..services import abilitazioni

    quadro = abilitazioni.quadro()
    if _helpers._ruoli_attivi():
        from .dipendenti import _schede_visibili

        visibili = _schede_visibili(request)
        if visibili is not None:
            quadro = {lid: v for lid, v in quadro.items() if lid in visibili}
    anagrafiche = {int(r["id"]): r for r in fetch_anagrafica_rows(ids=list(quadro))} if quadro else {}
    reparto_f = (request.GET.get("reparto") or "").strip() if filtra else ""
    stato_f = (request.GET.get("stato") or "").strip() if filtra else ""
    tipo_f = (request.GET.get("tipo") or "").strip() if filtra else ""
    righe, reparti = [], set()
    for lid, voci in quadro.items():
        r = anagrafiche.get(lid, {})
        reparto = str(r.get("reparto") or "").strip() or "Senza reparto"
        reparti.add(reparto)
        if reparto_f and reparto.casefold() != reparto_f.casefold():
            continue
        if tipo_f.isdigit():
            voci = [v for v in voci if v["tipo"].pk == int(tipo_f)]
        righe.append({"id": lid, "reparto": reparto, "voci": voci,
                      "nome": naming.nome_completo(r.get("nome"), r.get("cognome")) or f"#{lid}",
                      "ordine": f"{r.get('cognome') or ''} {r.get('nome') or ''}".casefold()})
    conta = abilitazioni.riepilogo({r["id"]: r["voci"] for r in righe})
    if stato_f in abilitazioni.ETICHETTE:
        for r in righe:
            r["voci"] = [v for v in r["voci"] if v["stato"] == stato_f]
    righe = [r for r in righe if r["voci"]]
    righe.sort(key=lambda r: (r["reparto"].casefold(), r["ordine"]))
    return righe, conta, sorted(reparti, key=str.casefold)


VEDI_QUADRO = {
    "da_sistemare": "Da sistemare",
    "in_scadenza": "In scadenza",
    "non_richieste": "Non richieste oggi",
    "mod128": "Processi MOD.128 non in regola",
}


@login_required
def qualifiche_quadro(request):
    """Qualifiche e abilitazioni: per persona, qualifiche possedute, processi MOD.128 e requisiti di oggi.

    Una pagina sola per le tre fonti (n.53, 10/12/2026); «Non richiesta oggi» dice il motivo
    (``services/qualifiche_quadro``). Ambito del ruolo di chi guarda, solo persone in forza
    (una persona cessata si apre con ``?persona=``).
    """
    from ..services.qualifiche_quadro import tipi_senza_regola

    righe, conta, reparti, filtri = _quadro_righe(request)
    return render(request, "anagrafica/pages/qualifiche_quadro.html", {
        "righe": righe, "conta": conta, "reparti": reparti, "filtri": filtri, "vedi_scelte": VEDI_QUADRO,
        "oggi": _oggi(), "tipi_senza_regola": tipi_senza_regola(),
        "puo_regole": _helpers._is_anagrafica_admin(request),
    })


def _quadro_righe(request, *, filtra: bool = True):
    """``(righe, conteggi, reparti, filtri)``; i conteggi sono senza il filtro ``vedi`` (le tessere filtrano)."""
    from ..services import abilitazioni
    from ..services import qualifiche_quadro as qq

    g = request.GET if filtra else {}
    filtri = {"reparto": (g.get("reparto") or "").strip(), "q": (g.get("q") or "").strip(),
              "vedi": (g.get("vedi") or "").strip(), "persona": (g.get("persona") or "").strip()}
    if filtri["vedi"] not in VEDI_QUADRO:
        filtri["vedi"] = ""
    visibili = None
    if _helpers._ruoli_attivi():
        from .dipendenti import _schede_visibili

        visibili = _schede_visibili(request)
    if filtri["persona"].isdigit():
        ids = {int(filtri["persona"])}
    else:
        filtri["persona"] = ""
        ids = abilitazioni.in_forza_ids()
    if visibili is not None:
        ids = {i for i in ids if i in visibili}
    anagrafiche = {int(r["id"]): r for r in fetch_anagrafica_rows(ids=sorted(ids))} if ids else {}
    reparti = sorted({str(r.get("reparto") or "").strip() or "Senza reparto" for r in anagrafiche.values()},
                     key=str.casefold)
    testo = filtri["q"].casefold()
    scelti: dict[int, dict] = {}
    for lid in ids:
        r = anagrafiche.get(lid, {})
        reparto = str(r.get("reparto") or "").strip() or "Senza reparto"
        if filtri["reparto"] and reparto.casefold() != filtri["reparto"].casefold():
            continue
        nome = naming.nome_completo(r.get("nome"), r.get("cognome")) or f"#{lid}"
        if testo and testo not in nome.casefold():
            continue
        scelti[lid] = {"id": lid, "nome": nome, "reparto": reparto,
                       "mansione": str(r.get("mansione") or "").strip(),
                       "ordine": f"{r.get('cognome') or ''} {r.get('nome') or ''}".casefold()}
    dati = qq.quadro(scelti.keys())
    conta = {"persone": len(scelti), "da_sistemare": 0, "in_scadenza": 0, "non_richieste": 0, "mod128": 0,
             "motivi": {codice: 0 for codice in qq.MOTIVI}}
    righe = []
    for lid, persona in scelti.items():
        d = dati.get(lid) or {"qualifiche": [], "processi": [], "requisiti": [], "conta": {}}
        c = d.get("conta") or {}
        conta["da_sistemare"] += 1 if c.get("da_sistemare") else 0
        conta["in_scadenza"] += 1 if c.get("in_scadenza") else 0
        conta["non_richieste"] += c.get("non_richieste", 0)
        conta["mod128"] += 1 if c.get("processi_ko") else 0
        for v in d["qualifiche"]:
            if v["motivo"]:
                conta["motivi"][v["motivo"]["codice"]] += 1
        vedi = filtri["vedi"]
        if (vedi == "da_sistemare" and not c.get("da_sistemare")) or (vedi == "in_scadenza" and not c.get("in_scadenza")) \
                or (vedi == "non_richieste" and not c.get("non_richieste")) or (vedi == "mod128" and not c.get("processi_ko")):
            continue
        righe.append({**persona, **d})
    righe.sort(key=lambda r: (r["reparto"].casefold(), r["ordine"]))
    conta["motivi_lista"] = [(qq.MOTIVI[k][0], n) for k, n in conta["motivi"].items() if n]
    return righe, conta, reparti, filtri


@login_required
@require_POST
def tipo_qualifica_delete(request, tipo_id: int):
    legacy_user = get_legacy_user(request.user)
    if not _helpers._is_anagrafica_admin(request):
        messages.error(request, "Non hai i permessi per eliminare tipi di qualifica.")
        return _helpers._back_to_caller(request, "anagrafica:qualifiche_list")

    tipo = get_object_or_404(TipoQualifica, pk=tipo_id)
    n_uso = tipo.assegnazioni.count()
    if n_uso:
        if tipo.is_active:
            tipo.is_active = False
            tipo.save(update_fields=["is_active"])
            messages.warning(request, f'"{tipo.nome}" è in uso ({n_uso} assegnazioni): disattivato (non eliminato) per preservare lo storico. Puoi riattivarlo dalla modifica.')
        else:
            messages.error(request, f'"{tipo.nome}" ha {n_uso} assegnazioni: non eliminabile (già disattivo).')
        return _helpers._back_to_caller(request, "anagrafica:qualifiche_list")

    nome = tipo.nome
    tipo.delete()
    messages.success(request, f'Tipo qualifica "{nome}" eliminato.')
    return _helpers._back_to_caller(request, "anagrafica:qualifiche_list")


def _build_candidati_qualifica(tipo, oggi) -> list[dict]:
    """Dipendenti (in forza) che detengono già la qualifica, con lo stato di
    rinnovo: scaduta / in scadenza (≤GIORNI_PREAVVISO) / valida. I nuovi rilasci si
    aggiungono dal picker. Pre-seleziona scadute e in scadenza."""
    from datetime import timedelta
    soglia = oggi + timedelta(days=GIORNI_PREAVVISO)
    ultima_per_id: dict[int, "DipendenteQualifica"] = {}
    for q in (DipendenteQualifica.objects.filter(tipo=tipo)
              .order_by("legacy_anagrafica_id", "-data_conseguimento", "-id")):
        ultima_per_id.setdefault(q.legacy_anagrafica_id, q)
    nomi = _helpers._build_nomi_map()
    ordine = _helpers._build_ordine_map()
    cessati = _helpers._mai_candidati_ids()
    out: list[dict] = []
    for lid, q in ultima_per_id.items():
        if lid in cessati:
            continue
        if q.data_scadenza is None:
            status = "valida"
        elif q.data_scadenza < oggi:
            status = "scaduta"
        elif q.data_scadenza <= soglia:
            status = "in_scadenza"
        else:
            status = "valida"
        out.append({
            "legacy_id": lid, "nome": nomi.get(lid, f"#{lid}"),
            "ultima": q, "status": status,
            "preselect": status in ("scaduta", "in_scadenza"),
        })
    order = {"scaduta": 0, "in_scadenza": 1, "valida": 2}
    out.sort(key=lambda c: (
        order.get(c["status"], 9),
        ordine.get(c["legacy_id"], c["nome"]).casefold(),
    ))
    return out


@login_required
def qualifica_sessioni_list(request):
    qs = QualificaSessione.objects.select_related("tipo").annotate(n_part=Count("qualifiche"))
    filtro_tipo = (request.GET.get("tipo") or "").strip()
    q_text = (request.GET.get("q") or "").strip()
    if filtro_tipo.isdigit():
        qs = qs.filter(tipo_id=int(filtro_tipo))
    if q_text:
        qs = qs.filter(Q(tipo__nome__icontains=q_text) | Q(ente__icontains=q_text))
    sessioni = list(qs.order_by("-data_conseguimento", "-id"))
    # Tipi con almeno una sessione, per il filtro a tendina.
    tipi_con_sessioni = list(
        TipoQualifica.objects.filter(sessioni__isnull=False).distinct().order_by("nome")
    )
    return render(request, "anagrafica/pages/qualifica_sessioni_list.html", {
        "sessioni": sessioni,
        "is_admin": _helpers._qualifiche_can_edit(request),
        "tipi_con_sessioni": tipi_con_sessioni,
        "filtro_tipo": filtro_tipo,
        "q_text": q_text,
    })


@login_required
def qualifica_sessione_create(request):
    if not _helpers._qualifiche_can_edit(request):
        messages.error(request, "Non hai i permessi per creare sessioni di rinnovo.")
        return redirect("anagrafica:qualifiche_list")

    from datetime import date as _date
    from django.utils import timezone as _tz
    from django.db import transaction

    oggi = _tz.localdate()
    tipi = list(TipoQualifica.objects.filter(is_active=True).order_by("categoria", "nome"))

    # ---- Step 2: salva la sessione e i record dei partecipanti ----------
    if request.method == "POST" and request.POST.get("step") == "2":
        try:
            tipo = TipoQualifica.objects.get(pk=request.POST.get("tipo_id", "").strip(), is_active=True)
        except (TipoQualifica.DoesNotExist, ValueError):
            messages.error(request, "Tipo qualifica non valido.")
            return redirect("anagrafica:qualifica_sessione_create")
        try:
            data_cons = _date.fromisoformat(request.POST.get("data_conseguimento", "").strip())
        except (ValueError, TypeError):
            messages.error(request, "Data conseguimento non valida.")
            return redirect("anagrafica:qualifica_sessione_create")
        data_scad = None
        ds_raw = (request.POST.get("data_scadenza") or "").strip()
        if ds_raw:
            try:
                data_scad = _date.fromisoformat(ds_raw)
            except (ValueError, TypeError):
                data_scad = None
        ente = (request.POST.get("ente") or "").strip()[:200]
        note = (request.POST.get("note") or "").strip()

        ids: list[int] = []
        seen: set[int] = set()
        raw = list(request.POST.getlist("dipendenti_selezionati"))
        raw += [x for x in (request.POST.get("extra_ids") or "").split(",")]
        for s in raw:
            s = str(s).strip()
            if s.isdigit():
                lid = int(s)
                if lid > 0 and lid not in seen:
                    seen.add(lid)
                    ids.append(lid)
        if not ids:
            messages.warning(request, "Nessun dipendente selezionato.")
            return redirect("anagrafica:qualifica_sessione_create")

        # Qualifica rilasciata da un corso: il rinnovo è un'edizione di quel corso, non una
        # registrazione a parte (services/qualifica_rinnovo). La qualifica si rinnova alla chiusura.
        from ..services.qualifica_rinnovo import dividi_per_corso
        gruppi = dividi_per_corso(tipo, ids)
        if gruppi:
            corso, ids_corso = gruppi[0]
            back = _helpers.back_sicuro(request, request.POST.get("back"))
            request.session["rinnovo_preselect"] = {"corso": corso.pk, "ids": ids_corso, "back": back}
            messages.info(request, f"«{tipo.nome}» si rinnova con il corso {corso.codice} «{corso.titolo}»: "
                                   f"{len(ids_corso)} person{'a' if len(ids_corso) == 1 else 'e'} da iscrivere. Scegli "
                                   "un'edizione già pianificata o crea la nuova: alla chiusura dell'edizione la "
                                   "qualifica si rinnova da sola.")
            for altro, ids_altro in gruppi[1:]:
                messages.warning(request, f"{len(ids_altro)} person{'a' if len(ids_altro) == 1 else 'e'} senza la "
                                          f"qualifica vanno al corso {altro.codice} «{altro.titolo}»: dopo questa "
                                          "edizione ripeti il rinnovo per loro.")
            return redirect(f"{reverse('anagrafica:formazione_sessione_create')}?corso={corso.pk}&rinnovo=1")

        with transaction.atomic():
            sess = QualificaSessione.objects.create(
                tipo=tipo, data_conseguimento=data_cons, data_scadenza=data_scad,
                ente=ente, note=note, created_by=request.user,
            )
            scad_eff = sess.scadenza_effettiva
            gia_recenti = 0
            for lid in ids:
                qual, _ = _helpers._upsert_dipendente_qualifica(
                    lid, tipo, data_cons, scad_eff, user=request.user, sessione=sess, non_indietro=True,
                )
                gia_recenti += int(getattr(qual, "gia_piu_recente", False))
        messages.success(
            request,
            f'Sessione «{tipo.nome}» del {data_cons:%d/%m/%Y}: {len(ids) - gia_recenti} qualifiche registrate/rinnovate.',
        )
        if gia_recenti:
            messages.info(request, f"{gia_recenti} person{'a' if gia_recenti == 1 else 'e'} con la qualifica già "
                                   "conseguita dopo questa data: la loro qualifica non cambia.")
        return redirect("anagrafica:qualifica_sessione_detail", sessione_id=sess.id)

    # ---- Pagina unica (GET) — form + candidati caricati dinamicamente ----
    # Se arriva ?tipo=<id> (da scadenzario / dettaglio qualifica / matrice) la
    # tabella candidati è renderizzata subito lato server (deep-link no-JS);
    # altrimenti si popola via HTMX al cambio del tipo nel select.
    pre_tipo = None
    pre_tipo_id = (request.GET.get("tipo") or "").strip()
    if pre_tipo_id.isdigit():
        pre_tipo = TipoQualifica.objects.filter(pk=int(pre_tipo_id), is_active=True).first()
    candidati = _build_candidati_qualifica(pre_tipo, oggi) if pre_tipo else []
    n_pre = sum(1 for c in candidati if c["preselect"])
    return render(request, "anagrafica/pages/qualifica_sessione_create.html", {
        "tipi": tipi, "oggi": oggi,
        "pre_tipo": pre_tipo, "candidati": candidati, "n_pre": n_pre,
        "corsi_rinnovo": _corsi_rinnovo(pre_tipo),
        "dipendenti_picker": _helpers._dipendenti_picker_rows(candidabili=True),
    })


@login_required
def qualifica_sessione_candidati(request):
    """Partial HTMX: tabella dei candidati (chi detiene già la qualifica, con
    stato di rinnovo) per il tipo selezionato. Popola dinamicamente la pagina di
    creazione sessione senza ricaricarla."""
    if not _helpers._qualifiche_can_edit(request):
        return HttpResponse(status=403)
    from django.utils import timezone as _tz
    raw = (request.GET.get("tipo") or request.GET.get("tipo_id") or "").strip()
    tipo = None
    if raw.isdigit():
        tipo = TipoQualifica.objects.filter(pk=int(raw), is_active=True).first()
    candidati = _build_candidati_qualifica(tipo, _tz.localdate()) if tipo else []
    n_pre = sum(1 for c in candidati if c["preselect"])
    return render(request, "anagrafica/pages/_qualifica_candidati.html", {
        "tipo": tipo, "candidati": candidati, "n_pre": n_pre, "corsi_rinnovo": _corsi_rinnovo(tipo),
    })


def _corsi_rinnovo(tipo) -> list:
    if tipo is None:
        return []
    from ..services.qualifica_rinnovo import corsi_del_tipo
    return list(corsi_del_tipo(tipo).values())


@login_required
def qualifica_sessione_detail(request, sessione_id: int):
    sess = get_object_or_404(QualificaSessione.objects.select_related("tipo"), pk=sessione_id)
    nomi = _helpers._build_nomi_map()
    ordine = _helpers._build_ordine_map()
    rows = [
        {"q": q, "nome": nomi.get(q.legacy_anagrafica_id, f"#{q.legacy_anagrafica_id}")}
        for q in sess.qualifiche.all()
    ]
    n_senza_attestato = sum(1 for r in rows if not r["q"].documento)
    rows.sort(key=lambda r: ordine.get(r["q"].legacy_anagrafica_id, r["nome"]).casefold())
    is_admin = _helpers._qualifiche_can_edit(request)
    from ..services.qualifica_rinnovo import corsi_del_tipo, edizioni_vicine
    vicine = [] if sess.training_session_id else list(edizioni_vicine(sess)[:5])
    return render(request, "anagrafica/pages/qualifica_sessione_detail.html", {
        "sess": sess,
        "edizioni_vicine": vicine,
        "corsi_rinnovo": list(corsi_del_tipo(sess.tipo).values()),
        "rows": rows,
        "n_senza_attestato": n_senza_attestato,
        "is_admin": is_admin,
        "dipendenti_picker": _helpers._dipendenti_picker_rows(candidabili=True) if is_admin else [],
    })


@login_required
@require_POST
def qualifica_sessione_collega(request, sessione_id: int):
    """La sessione di qualifica è un'edizione del corso che la rilascia: le lega (stesso evento)."""
    if not _helpers._qualifiche_can_edit(request):
        messages.error(request, "Permessi insufficienti.")
        return redirect("anagrafica:qualifica_sessione_detail", sessione_id=sessione_id)
    from ..models_formazione import TrainingSession
    from ..services.qualifica_rinnovo import collega
    sess = get_object_or_404(QualificaSessione.objects.select_related("tipo"), pk=sessione_id)
    edizione = get_object_or_404(TrainingSession.objects.select_related("corso"), pk=request.POST.get("edizione_id") or 0)
    try:
        esito = collega(sess, edizione)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("anagrafica:qualifica_sessione_detail", sessione_id=sessione_id)
    testo = f"Sessione collegata all'edizione {edizione.codice_sessione}."
    if esito["iscritti_ora"]:
        testo += f" {len(esito['iscritti_ora'])} partecipant{'e' if len(esito['iscritti_ora']) == 1 else 'i'} iscritt{'o' if len(esito['iscritti_ora']) == 1 else 'i'} all'edizione."
    messages.success(request, testo)
    if esito["non_iscritti"]:
        messages.warning(request, f"{len(esito['non_iscritti'])} partecipant{'e' if len(esito['non_iscritti']) == 1 else 'i'} "
                                  "non risulta fra gli iscritti dell'edizione, che è chiusa: per aggiungerl"
                                  f"{'o' if len(esito['non_iscritti']) == 1 else 'i'} riapri l'edizione.")
    _helpers._audit_safe(request, "qualifica_sessione_collega", "anagrafica",
                         {"sessione_id": sess.pk, "edizione_id": edizione.pk, **esito})
    return redirect("anagrafica:qualifica_sessione_detail", sessione_id=sessione_id)


@login_required
@require_POST
def qualifica_sessione_partecipante_add(request, sessione_id: int):
    if not _helpers._qualifiche_can_edit(request):
        messages.error(request, "Permessi insufficienti.")
        return redirect("anagrafica:qualifica_sessione_detail", sessione_id=sessione_id)
    sess = get_object_or_404(QualificaSessione.objects.select_related("tipo"), pk=sessione_id)
    try:
        lid = int(request.POST.get("legacy_id") or 0)
    except (ValueError, TypeError):
        lid = 0
    if lid > 0:
        qual, _ = _helpers._upsert_dipendente_qualifica(
            lid, sess.tipo, sess.data_conseguimento, sess.scadenza_effettiva,
            user=request.user, sessione=sess, non_indietro=True,
        )
        if getattr(qual, "gia_piu_recente", False):
            messages.info(request, "La persona ha già la qualifica conseguita dopo questa sessione: non cambia.")
        else:
            messages.success(request, "Partecipante aggiunto alla sessione.")
    else:
        messages.error(request, "Dipendente non valido.")
    return redirect("anagrafica:qualifica_sessione_detail", sessione_id=sessione_id)


@login_required
@require_POST
def qualifica_sessione_partecipante_remove(request, sessione_id: int, q_id: int):
    if not _helpers._qualifiche_can_edit(request):
        messages.error(request, "Permessi insufficienti.")
        return redirect("anagrafica:qualifica_sessione_detail", sessione_id=sessione_id)
    q = get_object_or_404(DipendenteQualifica, pk=q_id, sessione_id=sessione_id)
    # Stacca dalla sessione (la qualifica corrente del dipendente resta).
    q.sessione = None
    q.save(update_fields=["sessione"])
    messages.success(request, "Partecipante rimosso dalla sessione (qualifica conservata).")
    return redirect("anagrafica:qualifica_sessione_detail", sessione_id=sessione_id)


@login_required
@require_POST
def qualifica_sessione_delete(request, sessione_id: int):
    if not _helpers._qualifiche_can_edit(request):
        messages.error(request, "Permessi insufficienti.")
        return redirect("anagrafica:qualifica_sessioni_list")
    sess = get_object_or_404(QualificaSessione, pk=sessione_id)
    # SET_NULL: le qualifiche dei dipendenti restano, perdono solo il legame.
    sess.delete()
    messages.success(request, "Sessione eliminata (qualifiche dei dipendenti conservate).")
    return redirect("anagrafica:qualifica_sessioni_list")


@login_required
def qualifica_sessione_report_csv(request, sessione_id: int):
    """Esporta in CSV i partecipanti di una sessione di qualifica/abilitazione."""
    sess = get_object_or_404(QualificaSessione.objects.select_related("tipo"), pk=sessione_id)
    nomi = _helpers._build_nomi_map()
    ordine = _helpers._build_ordine_map()
    rows = sorted(
        sess.qualifiche.all(),
        key=lambda q: ordine.get(q.legacy_anagrafica_id, f"#{q.legacy_anagrafica_id}").casefold(),
    )

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    fname = f"sessione_qualifica_{sess.tipo.nome}_{sess.data_conseguimento:%Y%m%d}.csv".replace(" ", "_")
    response["Content-Disposition"] = f'attachment; filename="{fname}"'
    response.write("﻿")
    writer = safe_csv_writer(response, delimiter=";")
    writer.writerow(["Qualifica", "Ente", "Conseguimento", "Scadenza sessione"])
    writer.writerow([
        sess.tipo.nome, sess.ente or "",
        sess.data_conseguimento.strftime("%d-%m-%Y") if sess.data_conseguimento else "",
        sess.scadenza_effettiva.strftime("%d-%m-%Y") if sess.scadenza_effettiva else "",
    ])
    writer.writerow([])
    writer.writerow(["Dipendente", "ID anagrafica", "Conseguimento", "Scadenza"])
    for q in rows:
        writer.writerow([
            nomi.get(q.legacy_anagrafica_id, f"#{q.legacy_anagrafica_id}"),
            q.legacy_anagrafica_id,
            q.data_conseguimento.strftime("%d-%m-%Y") if q.data_conseguimento else "",
            q.data_scadenza.strftime("%d-%m-%Y") if q.data_scadenza else "",
        ])
    return response


# ---------------------------------------------------------------------------
# DPI catalogo — CRUD inline da anagrafica/impostazioni
# ---------------------------------------------------------------------------

def _dpi_parse_int(value) -> int | None:
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        parsed = int(raw)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _dpi_validate_image(uploaded) -> str | None:
    if uploaded is None:
        return None
    try:
        from core.upload_mime import validate_extension_and_mime
        validate_extension_and_mime(
            uploaded,
            allowed_extensions={".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"},
            allowed_mimes={"image/jpeg", "image/png", "image/webp", "image/gif", "image/bmp", "image/x-ms-bmp"},
            label=getattr(uploaded, "name", "immagine"),
        )
    except Exception as exc:
        return str(exc)
    return None


@login_required
@require_POST
def dpi_categoria_create(request):
    ok, resp = _helpers._impostazioni_admin_check(request, "dpi")
    if not ok:
        return resp
    from dpi.models import CategoriaDPI, normalizza_icona_dpi
    nome = (request.POST.get("nome") or "").strip()
    if not nome:
        messages.error(request, "Il nome della categoria DPI è obbligatorio.")
        return _helpers._redirect_impostazioni("dpi")
    cat = CategoriaDPI(
        nome=nome,
        descrizione=(request.POST.get("descrizione") or "").strip(),
        icona_emoji=normalizza_icona_dpi(request.POST.get("icona_emoji")),
        vita_utile_giorni=_dpi_parse_int(request.POST.get("vita_utile_giorni")),
        obbligatoria_mansionario=request.POST.get("obbligatoria_mansionario") == "1",
        unita_misura=(request.POST.get("unita_misura") or "pz").strip() or "pz",
        scorta_minima=_dpi_parse_int(request.POST.get("scorta_minima")) or 0,
        is_active=True,
        order_index=_dpi_parse_int(request.POST.get("order_index")) or 0,
    )
    uploaded = request.FILES.get("immagine")
    if uploaded:
        err = _dpi_validate_image(uploaded)
        if err:
            messages.error(request, err)
            return _helpers._redirect_impostazioni("dpi")
        cat.immagine = uploaded
    cat.save()
    messages.success(request, f'Categoria DPI "{nome}" creata.')
    return _helpers._redirect_impostazioni("dpi")


@login_required
@require_POST
def dpi_categoria_edit(request, pk: int):
    ok, resp = _helpers._impostazioni_admin_check(request, "dpi")
    if not ok:
        return resp
    from dpi.models import CategoriaDPI, normalizza_icona_dpi
    cat = get_object_or_404(CategoriaDPI, pk=pk)
    nome = (request.POST.get("nome") or "").strip()
    if not nome:
        messages.error(request, "Il nome della categoria DPI è obbligatorio.")
        return _helpers._redirect_impostazioni("dpi")
    cat.nome = nome
    cat.descrizione = (request.POST.get("descrizione") or "").strip()
    cat.icona_emoji = normalizza_icona_dpi(request.POST.get("icona_emoji"))
    cat.vita_utile_giorni = _dpi_parse_int(request.POST.get("vita_utile_giorni"))
    cat.obbligatoria_mansionario = request.POST.get("obbligatoria_mansionario") == "1"
    cat.unita_misura = (request.POST.get("unita_misura") or "pz").strip() or "pz"
    cat.scorta_minima = _dpi_parse_int(request.POST.get("scorta_minima")) or 0
    cat.is_active = request.POST.get("is_active") == "1"
    cat.order_index = _dpi_parse_int(request.POST.get("order_index")) or 0
    uploaded = request.FILES.get("immagine")
    if uploaded:
        err = _dpi_validate_image(uploaded)
        if err:
            messages.error(request, err)
            return _helpers._redirect_impostazioni("dpi")
        cat.immagine = uploaded
    cat.save()
    messages.success(request, f'Categoria DPI "{cat.nome}" aggiornata.')
    return _helpers._redirect_impostazioni("dpi")


@login_required
@require_POST
def dpi_categoria_delete(request, pk: int):
    ok, resp = _helpers._impostazioni_admin_check(request, "dpi")
    if not ok:
        return resp
    from dpi.models import CategoriaDPI
    cat = get_object_or_404(CategoriaDPI, pk=pk)
    if cat.richieste.exists():
        messages.error(request, f'"{cat.nome}" ha richieste associate — disattivala invece di eliminarla.')
        return _helpers._redirect_impostazioni("dpi")
    nome = cat.nome
    cat.delete()
    messages.success(request, f'Categoria DPI "{nome}" eliminata.')
    return _helpers._redirect_impostazioni("dpi")


@login_required
@require_POST
def dpi_tipo_create(request):
    ok, resp = _helpers._impostazioni_admin_check(request, "dpi")
    if not ok:
        return resp
    from dpi.models import CategoriaDPI, TipoDPI
    categoria_id = (request.POST.get("categoria_id") or "").strip()
    nome = (request.POST.get("nome") or "").strip()
    if not categoria_id or not nome:
        messages.error(request, "Categoria e nome del tipo DPI sono obbligatori.")
        return _helpers._redirect_impostazioni("dpi")
    try:
        categoria = CategoriaDPI.objects.get(pk=int(categoria_id))
    except (CategoriaDPI.DoesNotExist, ValueError):
        messages.error(request, "Categoria DPI non valida.")
        return _helpers._redirect_impostazioni("dpi")
    if TipoDPI.objects.filter(categoria=categoria, nome=nome).exists():
        messages.error(request, f'Esiste già un tipo "{nome}" in questa categoria.')
        return _helpers._redirect_impostazioni("dpi")
    TipoDPI.objects.create(
        categoria=categoria,
        nome=nome,
        descrizione=(request.POST.get("descrizione") or "").strip(),
        ordine=_dpi_parse_int(request.POST.get("ordine")) or 0,
        is_active=True,
    )
    messages.success(request, f'Tipo DPI "{nome}" creato.')
    return _helpers._redirect_impostazioni("dpi")


@login_required
@require_POST
def dpi_tipo_edit(request, pk: int):
    ok, resp = _helpers._impostazioni_admin_check(request, "dpi")
    if not ok:
        return resp
    from dpi.models import TipoDPI
    tipo = get_object_or_404(TipoDPI, pk=pk)
    nome = (request.POST.get("nome") or "").strip()
    if not nome:
        messages.error(request, "Il nome del tipo DPI è obbligatorio.")
        return _helpers._redirect_impostazioni("dpi")
    tipo.nome = nome
    tipo.descrizione = (request.POST.get("descrizione") or "").strip()
    tipo.ordine = _dpi_parse_int(request.POST.get("ordine")) or 0
    tipo.is_active = request.POST.get("is_active") == "1"
    tipo.save()
    messages.success(request, f'Tipo DPI "{tipo.nome}" aggiornato.')
    return _helpers._redirect_impostazioni("dpi")


@login_required
@require_POST
def dpi_tipo_delete(request, pk: int):
    ok, resp = _helpers._impostazioni_admin_check(request, "dpi")
    if not ok:
        return resp
    from dpi.models import TipoDPI
    tipo = get_object_or_404(TipoDPI, pk=pk)
    if tipo.modelli.exists():
        messages.error(request, f'"{tipo.nome}" ha modelli associati — eliminali prima.')
        return _helpers._redirect_impostazioni("dpi")
    nome = tipo.nome
    tipo.delete()
    messages.success(request, f'Tipo DPI "{nome}" eliminato.')
    return _helpers._redirect_impostazioni("dpi")


@login_required
@require_POST
def dpi_modello_create(request):
    ok, resp = _helpers._impostazioni_admin_check(request, "dpi")
    if not ok:
        return resp
    from dpi.models import TipoDPI, ModelloDPI
    tipo_id = (request.POST.get("tipo_id") or "").strip()
    codice = (request.POST.get("codice") or "").strip()
    nome = (request.POST.get("nome") or "").strip()
    if not tipo_id or not codice or not nome:
        messages.error(request, "Tipo, codice e nome del modello DPI sono obbligatori.")
        return _helpers._redirect_impostazioni("dpi")
    try:
        tipo = TipoDPI.objects.select_related("categoria").get(pk=int(tipo_id))
    except (TipoDPI.DoesNotExist, ValueError):
        messages.error(request, "Tipo DPI non valido.")
        return _helpers._redirect_impostazioni("dpi")
    if ModelloDPI.objects.filter(codice=codice).exists():
        messages.error(request, f'Esiste già un modello con codice "{codice}".')
        return _helpers._redirect_impostazioni("dpi")
    modello = ModelloDPI(
        tipo=tipo, codice=codice, nome=nome,
        produttore=(request.POST.get("produttore") or "").strip(),
        descrizione=(request.POST.get("descrizione") or "").strip(),
        vita_utile_giorni=_dpi_parse_int(request.POST.get("vita_utile_giorni")),
        is_active=True,
    )
    uploaded = request.FILES.get("immagine")
    if uploaded:
        err = _dpi_validate_image(uploaded)
        if err:
            messages.error(request, err)
            return _helpers._redirect_impostazioni("dpi")
        modello.immagine = uploaded
    modello.save()
    messages.success(request, f'Modello DPI "{codice}" creato.')
    return _helpers._redirect_impostazioni("dpi")


@login_required
@require_POST
def dpi_modello_edit(request, pk: int):
    ok, resp = _helpers._impostazioni_admin_check(request, "dpi")
    if not ok:
        return resp
    from dpi.models import ModelloDPI
    modello = get_object_or_404(ModelloDPI, pk=pk)
    nome = (request.POST.get("nome") or "").strip()
    if not nome:
        messages.error(request, "Il nome del modello DPI è obbligatorio.")
        return _helpers._redirect_impostazioni("dpi")
    modello.nome = nome
    modello.produttore = (request.POST.get("produttore") or "").strip()
    modello.descrizione = (request.POST.get("descrizione") or "").strip()
    modello.vita_utile_giorni = _dpi_parse_int(request.POST.get("vita_utile_giorni"))
    modello.is_active = request.POST.get("is_active") == "1"
    uploaded = request.FILES.get("immagine")
    if uploaded:
        err = _dpi_validate_image(uploaded)
        if err:
            messages.error(request, err)
            return _helpers._redirect_impostazioni("dpi")
        modello.immagine = uploaded
    modello.save()
    messages.success(request, f'Modello DPI "{modello.codice}" aggiornato.')
    return _helpers._redirect_impostazioni("dpi")


@login_required
@require_POST
def dpi_modello_delete(request, pk: int):
    ok, resp = _helpers._impostazioni_admin_check(request, "dpi")
    if not ok:
        return resp
    from dpi.models import ModelloDPI
    modello = get_object_or_404(ModelloDPI, pk=pk)
    if modello.taglie.exists():
        messages.error(request, f'"{modello.codice}" ha taglie associate — eliminale prima.')
        return _helpers._redirect_impostazioni("dpi")
    codice = modello.codice
    modello.delete()
    messages.success(request, f'Modello DPI "{codice}" eliminato.')
    return _helpers._redirect_impostazioni("dpi")


@login_required
@require_POST
def dpi_taglia_create(request):
    ok, resp = _helpers._impostazioni_admin_check(request, "dpi")
    if not ok:
        return resp
    from dpi.models import ModelloDPI, TagliaDPI as _TagliaDPI
    modello_id = (request.POST.get("modello_id") or "").strip()
    valore = (request.POST.get("valore") or "").strip()
    if not modello_id or not valore:
        messages.error(request, "Modello e valore della taglia DPI sono obbligatori.")
        return _helpers._redirect_impostazioni("dpi")
    try:
        modello = ModelloDPI.objects.get(pk=int(modello_id))
    except (ModelloDPI.DoesNotExist, ValueError):
        messages.error(request, "Modello DPI non valido.")
        return _helpers._redirect_impostazioni("dpi")
    if _TagliaDPI.objects.filter(modello=modello, valore=valore).exists():
        messages.error(request, f'Esiste già la taglia "{valore}" per questo modello.')
        return _helpers._redirect_impostazioni("dpi")
    _TagliaDPI.objects.create(
        modello=modello,
        valore=valore,
        ordine=_dpi_parse_int(request.POST.get("ordine")) or 0,
        is_active=True,
    )
    messages.success(request, f'Taglia DPI "{valore}" creata.')
    return _helpers._redirect_impostazioni("dpi")


@login_required
@require_POST
def dpi_taglia_edit(request, pk: int):
    ok, resp = _helpers._impostazioni_admin_check(request, "dpi")
    if not ok:
        return resp
    from dpi.models import TagliaDPI as _TagliaDPI
    taglia = get_object_or_404(_TagliaDPI, pk=pk)
    valore = (request.POST.get("valore") or "").strip()
    if not valore:
        messages.error(request, "Il valore della taglia DPI è obbligatorio.")
        return _helpers._redirect_impostazioni("dpi")
    taglia.valore = valore
    taglia.ordine = _dpi_parse_int(request.POST.get("ordine")) or 0
    taglia.is_active = request.POST.get("is_active") == "1"
    taglia.save()
    messages.success(request, f'Taglia DPI "{taglia.valore}" aggiornata.')
    return _helpers._redirect_impostazioni("dpi")


@login_required
@require_POST
def dpi_taglia_delete(request, pk: int):
    ok, resp = _helpers._impostazioni_admin_check(request, "dpi")
    if not ok:
        return resp
    from dpi.models import TagliaDPI as _TagliaDPI
    taglia = get_object_or_404(_TagliaDPI, pk=pk)
    valore = taglia.valore
    taglia.delete()
    messages.success(request, f'Taglia DPI "{valore}" eliminata.')
    return _helpers._redirect_impostazioni("dpi")


# ---------------------------------------------------------------------------
# Skill Matrix MOD.187 — validazione abbinamento competenza→asset (F2a, UI)
# ---------------------------------------------------------------------------

@login_required
def skm_match_validazione(request):
    """Specchietto in-portal per abbinare le competenze-macchina MOD.187 agli
    asset **reali** dell'ambiente (dev o prod) e **confermare** il match — è il
    gate F2a, propedeutico all'import baseline.

    Lavora sugli asset live e salva nel catalogo ``CompetenzaSkm``: NON scrive
    baseline (nessuna ``AbilitazioneMacchina``). Le conferme manuali sono
    preservate dalle ri-sincronizzazioni.
    Accesso: ``_check_hr_permission`` (ACL formale in F7).
    """
    from ..acl_bootstrap import PERM_SKM_MANAGE
    if not _check_skm_permission(request, PERM_SKM_MANAGE):
        messages.error(request, "Non hai i permessi per la validazione Skill Matrix.")
        return redirect("anagrafica:index")

    from ..models import CompetenzaSkm
    from ..services.skillmatrix_seed import sincronizza_catalogo

    if request.method == "POST":
        azione = request.POST.get("azione", "")
        if azione == "sincronizza":
            stats = sincronizza_catalogo()
            messages.success(
                request,
                f"Catalogo sincronizzato dagli asset live: {stats['macchine']} macchine "
                f"({stats['esatti']} esatti, {stats['parziali']} parziali, "
                f"{stats['assenti']} assenti; {stats['confermati']} confermati). "
                f"Processi {stats['processi']} (collegati a qualifica {stats['processi_collegati']}).",
            )
            return redirect("anagrafica:skm_match_validazione")

        if azione == "salva":
            from assets.models import Asset
            macchine = list(CompetenzaSkm.objects.filter(tipo=CompetenzaSkm.TIPO_MACCHINA))
            tag_richiesti = {
                (request.POST.get(f"asset_{c.id}") or "").strip()
                for c in macchine
            }
            tag_richiesti.discard("")
            asset_per_tag = {
                a.asset_tag: a for a in Asset.objects.filter(asset_tag__in=tag_richiesti)
            } if tag_richiesti else {}
            n_conf = n_escl = n_aperti = n_err = 0
            for c in macchine:
                dec = request.POST.get(f"decisione_{c.id}", "da_validare")
                tag = (request.POST.get(f"asset_{c.id}") or "").strip()
                if dec == "conferma":
                    asset = asset_per_tag.get(tag)
                    if asset is None:
                        n_err += 1
                        continue
                    c.asset = asset
                    c.match_confermato = True
                    n_conf += 1
                elif dec == "escludi":
                    c.asset = None
                    c.match_confermato = True
                    n_escl += 1
                else:  # da_validare: aggiorna l'asset proposto ma non confermare
                    asset = asset_per_tag.get(tag) if tag else None
                    if asset is not None:
                        c.asset = asset
                    c.match_confermato = False
                    n_aperti += 1
                c.save()
            msg = f"Salvato: {n_conf} confermati, {n_escl} esclusi, {n_aperti} da validare."
            if n_err:
                messages.warning(request, msg + f" {n_err} righe non salvate (asset_tag non valido).")
            else:
                messages.success(request, msg)
            return redirect("anagrafica:skm_match_validazione")

    macchine = list(
        CompetenzaSkm.objects.filter(tipo=CompetenzaSkm.TIPO_MACCHINA)
        .select_related("asset").order_by("competenza_key")
    )

    def _stato(c):
        if c.match_confermato:
            return "confermato" if c.asset_id else "escluso"
        return "da_validare"

    ordine = {"da_validare": 0, "confermato": 1, "escluso": 2}
    righe = sorted(
        ({"c": c, "stato": _stato(c)} for c in macchine),
        key=lambda r: (ordine.get(r["stato"], 9), r["c"].competenza_key),
    )
    n_conf = sum(1 for r in righe if r["stato"] == "confermato")
    n_escl = sum(1 for r in righe if r["stato"] == "escluso")
    n_val = sum(1 for r in righe if r["stato"] == "da_validare")

    # Datalist asset: esclude i tipi palesemente non-macchina per ridurre rumore.
    from assets.models import Asset
    nonmacc = {"PC", "NOTEBOOK", "SERVER", "VM", "FIREWALL", "STAMPANTE", "FONIA", "CCTV"}
    asset_opts = list(
        Asset.objects.exclude(asset_type__in=nonmacc)
        .only("id", "asset_tag", "name").order_by("asset_tag")
    )

    return render(request, "anagrafica/pages/skm_match_validazione.html", {
        "righe": righe,
        "n_tot": len(righe),
        "n_conf": n_conf,
        "n_escl": n_escl,
        "n_val": n_val,
        "catalogo_vuoto": len(righe) == 0,
        "asset_opts": asset_opts,
    })


# ---------------------------------------------------------------------------
# Skill Matrix MOD.187 — matrice persone × macchine (F4)
# ---------------------------------------------------------------------------

@login_required
def skill_matrix_macchina(request):
    """Matrice **persone × mansioni** con livelli I/L/U/O (MOD.187).

    Colonne raggruppate per reparto con il CAR sopra, persone raggruppate per
    reparto (CAR per primo), come nel modulo. Clic su una cella: scheda a destra
    (``skm_scheda``) con livello, storico e, per chi gestisce, modifica
    (``skm_azione``). Esporta: CSV (storico), Excel, PDF «Report HUB», PDF
    «MOD.187» (``?format=csv|xlsx|pdf_hub|pdf_mod``), sempre con i filtri a schermo
    e, se ci sono, solo le persone selezionate (``persone=1,2``).
    """
    from ..acl_bootstrap import PERM_SKM_MANAGE, PERM_SKM_VIEW
    if not _check_skm_permission(request, PERM_SKM_VIEW):
        messages.error(request, "Non hai i permessi per la Skill Matrix macchine.")
        return redirect("anagrafica:index")

    import datetime as _dt
    from urllib.parse import quote as _quote

    from django.utils import timezone

    from ..models import ContinuitaOperativa, SkillMatrixConfig
    from ..services import skillmatrix_resolver as resolver
    from ..services import skillmatrix_vista as vista

    config = SkillMatrixConfig.get_instance()
    oggi = timezone.localdate()
    filtro_reparto = (request.GET.get("reparto") or "").strip()
    solo = (request.GET.get("solo") or "").strip()
    solo = solo if solo in ("rivalutare", "sospese", "sospendere") else ""
    solo_macchine = request.GET.get("tipo") == "macchine"
    formato = (request.GET.get("format") or "").strip()
    persone_sel = [int(x) for x in (request.GET.get("persone") or "").split(",") if x.strip().isdigit()] or None

    # Macchine scoperte / a rischio uomo-solo (tessere e filtro ?macchine=).
    from ..models import CompetenzaSkm
    macchine_rep = [
        c for c in CompetenzaSkm.objects.filter(tipo=CompetenzaSkm.TIPO_MACCHINA, asset__isnull=False,
                                                attiva=True).select_related("asset", "reparto")
        if not filtro_reparto or (c.reparto_effettivo or "").casefold() == filtro_reparto.casefold()
    ]
    _scoperte_tutte = set(resolver.macchine_scoperte(None))
    scoperte_ids = {c.asset_id for c in macchine_rep if c.asset_id in _scoperte_tutte}
    uomo_solo_ids = {c.asset_id for c in macchine_rep if resolver.kpi_uomo_solo(c.asset, config=config)["a_rischio"]}
    filtro_macchine = (request.GET.get("macchine") or "").strip()
    macchine_ids = None
    if filtro_macchine == "scoperte":
        macchine_ids = scoperte_ids
    elif filtro_macchine == "uomo_solo":
        macchine_ids = uomo_solo_ids
    else:
        filtro_macchine = ""

    # La Skill Matrix di una sola macchina o di un solo processo: ``?colonna=<id colonna>``
    # (clic sull'intestazione) oppure ``?macchina=<id asset>`` (dalla scheda della macchina).
    colonna_sel = None
    macchina_senza_colonna = None
    _col_raw = (request.GET.get("colonna") or "").strip()
    _mac_raw = (request.GET.get("macchina") or "").strip()
    _colonne_matrice = (CompetenzaSkm.objects.filter(attiva=True, responsabilita_reparto__isnull=True,
                                                     responsabilita_area__isnull=True)
                        .filter(Q(tipo=CompetenzaSkm.TIPO_MACCHINA, asset__isnull=False)
                                | Q(tipo=CompetenzaSkm.TIPO_PROCESSO))
                        .select_related("asset", "reparto"))
    if _col_raw.isdigit():
        colonna_sel = _colonne_matrice.filter(pk=int(_col_raw)).first()
    elif _mac_raw.isdigit():
        colonna_sel = (_colonne_matrice.filter(asset_id=int(_mac_raw), tipo=CompetenzaSkm.TIPO_MACCHINA)
                       .order_by("pk").first())
        if colonna_sel is None:
            from assets.models import Asset
            macchina_senza_colonna = Asset.objects.filter(pk=int(_mac_raw)).only("pk", "name").first()

    if colonna_sel is not None:
        # Una colonna sola: gli altri filtri (reparto, «solo…», scoperte) non si sommano.
        filtro_macchine, macchine_ids, solo, solo_macchine = "", None, "", False
        dati = vista.costruisci(persone=persone_sel, colonne_ids={colonna_sel.pk}, oggi=oggi)
    else:
        dati = vista.costruisci(reparto=filtro_reparto, solo=solo,
                                solo_macchine=solo_macchine or bool(macchine_ids is not None),
                                persone=persone_sel, macchine_ids=macchine_ids, oggi=oggi)
    righe = dati["righe"]

    # Disponibilità per una data scelta (Skill Matrix × assenze), fail-safe.
    data_str = (request.GET.get("data") or "").strip()
    try:
        data_sel = _dt.date.fromisoformat(data_str) if data_str else oggi
    except ValueError:
        data_sel = oggi
    disp_map: dict[int, list[dict]] = {}
    if righe:
        try:
            from assenze.availability import disponibilita_per_anagrafica
            disp_map = disponibilita_per_anagrafica(sorted(r["lid"] for r in righe), data_sel, data_sel)
        except Exception:
            logger.warning("Skill Matrix: disponibilità assenze non risolta", exc_info=True)
    for r in righe:
        assenze_lid = disp_map.get(r["lid"], [])
        r["disp_assenze"] = assenze_lid
        if any(a["stato"] == "confermata" for a in assenze_lid):
            r["disp_stato"] = "assente"
        elif any(a["stato"] == "pendente" for a in assenze_lid):
            r["disp_stato"] = "da_confermare"
        else:
            r["disp_stato"] = "presente"

    def _disp_testo(r):
        if r["disp_stato"] == "assente":
            tipi = []
            for a in r["disp_assenze"]:
                if a["stato"] != "confermata":
                    continue
                t = a["tipo"] + (" (parziale)" if a.get("parziale") else "")
                if t not in tipi:
                    tipi.append(t)
            return "assente (%s)" % ", ".join(tipi) if tipi else "assente"
        return "da confermare" if r["disp_stato"] == "da_confermare" else ""

    if formato in ("csv", "xlsx"):
        intest = ["Dipendente", "Reparto", "Ruolo", "Orario", f"Disponibilità {data_sel.strftime('%d/%m/%Y')}"] + [
            col["nome"] for col in dati["colonne"]]
        corpo = [[r["nome"], r["reparto"], r["ruolo"], r["orario"], _disp_testo(r)]
                 + [(cella["livello"] if cella else "") for cella in r["celle"]] for r in righe]
        if formato == "xlsx":
            from core.excel_export import make_xlsx_response
            for k in vista.LIVELLI:
                corpo.append([f"Totale {k} – {vista.LEGENDA[k]}", "", "", "", ""] + [col["conta"][k] for col in dati["colonne"]])
            corpo.append(["Operativi", "", "", "", ""] + [col["operativi"] for col in dati["colonne"]])
            _audit_skm(request, "skill_matrix_export", {"formato": "xlsx", "righe": len(righe)})
            return make_xlsx_response(filename="skill_matrix.xlsx", columns=intest, rows=corpo,
                                      sheet_title="Skill Matrix", title="Skill Matrix — abilitazioni",
                                      filters_label=_filtri_testo(filtro_reparto, solo, solo_macchine, persone_sel,
                                                                  colonna=colonna_sel.nome if colonna_sel else ""))
        resp = HttpResponse(content_type=CSV_CONTENT_TYPE)
        resp["Content-Disposition"] = 'attachment; filename="skill_matrix_macchina.csv"'
        resp.write(BOM)  # una volta sola: Excel riconosce l'UTF-8
        writer = safe_csv_writer(resp, delimiter=";")
        writer.writerow(intest)
        for riga in corpo:
            writer.writerow(riga)
        return resp

    prontezza = resolver.prontezza_squadra(filtro_reparto or None, config=config)
    kpi = {
        "prontezza": prontezza,
        "scoperte": len(scoperte_ids),
        "uomo_solo": len(uomo_solo_ids),
        "continuita_persa": sum(1 for co in ContinuitaOperativa.objects.all()
                                if co.stato() == ContinuitaOperativa.STATO_PERSA),
        "rivalutare": dati["n_rivalutare"],
        "sospendere": dati["n_sospendere"],
    }

    if formato in ("pdf_hub", "pdf_mod"):
        from ..services import skillmatrix_pdf as pdf
        if formato == "pdf_mod":
            contenuto = pdf.pdf_mod187(
                dati, data_documento=data_sel, reparto=filtro_reparto,
                piede=f"Situazione al {timezone.localtime():%d/%m/%Y %H:%M}: copia di lavoro, non è un'emissione approvata "
                      "(le emissioni firmate sono in Skill Matrix → Emissioni MOD.187)")
            nome_file = "MOD.187_skill_matrix.pdf"
        else:
            pct = prontezza.get("percentuale") if isinstance(prontezza, dict) else None
            contenuto = pdf.pdf_hub(dati, kpi=[
                (f"{pct}%".replace(".", ",") if pct is not None else "—", "Prontezza squadra", "#06b6d4"),
                (kpi["scoperte"], "Macchine scoperte", "#16a34a"),
                (kpi["uomo_solo"], f"Rischio uomo-solo (meno di {config.soglia_uomo_solo} operativi)", "#f59e0b"),
                (kpi["rivalutare"], "Abilitazioni da rivalutare", "#dc2626"),
            ], filtri=_filtri_testo(filtro_reparto, solo, solo_macchine, persone_sel,
                                    colonna=colonna_sel.nome if colonna_sel else "")
                + f" · disponibilità al {data_sel:%d/%m/%Y}",
                generato_da=(request.user.get_full_name() or request.user.get_username()), quando=timezone.localtime())
            nome_file = "skill_matrix_report_hub.pdf"
        _audit_skm(request, "skill_matrix_export", {"formato": formato, "righe": len(righe)})
        resp = HttpResponse(contenuto, content_type="application/pdf")
        resp["Content-Disposition"] = f'inline; filename="{nome_file}"'
        return resp

    for r in righe:
        r["celle_ui"] = list(zip(r["celle"], [col["id"] for col in dati["colonne"]]))

    # Una colonna sola: accanto al livello si leggono stato, livello richiesto e rivalutazione.
    colonna_info = None
    if colonna_sel is not None and dati["colonne"]:
        _col = dati["colonne"][0]
        for r in righe:
            cella = r["celle"][0] if r["celle"] else None
            r["cella_unica"] = cella
            if cella:
                cella["stato_testo"] = ("Sospesa" if cella["sospesa"] else "Da sospendere" if cella["da_sospendere"]
                                        else "Operativo" if cella["operativa"] else "In addestramento")
        colonna_info = {
            "id": _col["id"], "nome": _col["nome"], "macchina": _col["macchina"], "asset_id": _col["asset_id"],
            "reparto": _col["reparto"], "in_lista": _col["totale"], "operativi": _col["operativi"],
            "conta": [(k, _col["conta"][k]) for k in vista.LIVELLI if _col["conta"][k]],
            "uomo_solo": _col["macchina"] and _col["asset_id"] in uomo_solo_ids,
            "scoperta": _col["macchina"] and _col["asset_id"] in _scoperte_tutte,
        }

    # Emissioni MOD.187 e verifica semestrale per reparto (MT CN 06 §8.4-8.5): sulla
    # matrice completa, così l'impronta è quella che usa l'emissione.
    from ..services import skillmatrix_emissioni as em
    from ..views_skm import contesto_invio
    filtrata = bool(filtro_reparto or solo or solo_macchine or persone_sel or macchine_ids is not None
                    or colonna_sel is not None)
    stato_reparti = em.stato_reparti(vista.costruisci(oggi=oggi) if filtrata else dati, oggi=oggi)
    for g in list(dati["gruppi_colonne"]) + list(dati.get("gruppi_righe") or []):
        g["stato"] = stato_reparti.get(g["reparto"])
    da_emettere = [rep for rep, st in stato_reparti.items()
                   if st["modificata"] and not st["in_firma"]
                   and (not filtro_reparto or rep.casefold() == filtro_reparto.casefold())]
    in_firma = sorted({st["in_firma"].pk: st["in_firma"] for st in stato_reparti.values() if st["in_firma"]}.values(),
                      key=lambda e: e.numero)
    qs = request.GET.copy()
    for k in ("format", "persone", "apri"):
        qs.pop(k, None)
    qs_base = qs.urlencode()
    return render(request, "anagrafica/pages/skill_matrix_macchina.html", {
        "dati": dati,
        "macchine": dati["colonne"],
        "righe": righe,
        "reparti": dati["reparti"],
        "filtro_reparto": filtro_reparto,
        "solo": solo,
        "solo_macchine": solo_macchine,
        "totale_persone": len(righe),
        "config": config,
        "kpi": kpi,
        "matrice_vuota": (len(righe) == 0 and not filtro_macchine and not solo and not filtro_reparto
                          and colonna_sel is None),
        "colonna_sel": colonna_info,
        "macchina_senza_colonna": macchina_senza_colonna,
        "n_macchine": len(dati["colonne"]),
        "filtro_macchine": filtro_macchine,
        "kpi_qs_reparto": f"reparto={_quote(filtro_reparto)}" if filtro_reparto else "",
        "data_sel": data_sel,
        "n_assenti": sum(1 for r in righe if r["disp_stato"] == "assente"),
        "n_da_confermare": sum(1 for r in righe if r["disp_stato"] == "da_confermare"),
        "can_manage": _check_skm_permission(request, PERM_SKM_MANAGE),
        "can_impostazioni": impostazioni_o(request, "anagrafica", lambda r: _check_skm_permission(r, PERM_SKM_MANAGE)),
        "qs_base": qs_base,
        "apri": (request.GET.get("apri") or "").strip(),
        "legenda": [(k, config.etichetta(k), vista.LEGENDA[k]) for k in vista.LIVELLI],
        "da_emettere": sorted(da_emettere, key=str.casefold),
        "in_firma": in_firma,
        "invio": contesto_invio(request) if _check_skm_permission(request, PERM_SKM_MANAGE) else {},
        "reparti_emissione": sorted(stato_reparti, key=str.casefold),
    })


def _filtri_testo(reparto: str, solo: str, solo_macchine: bool, persone, colonna: str = "") -> str:
    parti = [f"solo {colonna}" if colonna else (reparto or "Tutti i reparti")]
    if solo == "rivalutare":
        parti.append("solo da rivalutare")
    elif solo == "sospese":
        parti.append("solo sospese")
    elif solo == "sospendere":
        parti.append("solo da sospendere (requisito scaduto o mancante)")
    if solo_macchine:
        parti.append("solo macchine")
    if persone:
        parti.append(f"{len(persone)} persone scelte")
    return " · ".join(parti)


def _audit_skm(request, azione: str, dettaglio: dict) -> None:
    try:
        from core.audit import log_action
        log_action(request, azione, "anagrafica", dettaglio)
    except Exception:  # noqa: BLE001 - l'export non si ferma per il registro
        logger.warning("Skill Matrix: audit non scritto (%s)", azione, exc_info=True)


# ---------------------------------------------------------------------------
# Skill Matrix MOD.187 — refresh semestrale CAR (F6)
# ---------------------------------------------------------------------------

@login_required
def skm_refresh(request):
    """Schermata CAR di **refresh** delle abilitazioni del reparto (MOD.187).

    ① Rivaluta le persone in lista sulle mansioni del reparto, macchine e processi
    (conferma / modifica livello / rimuovi); dove la mansione ha competenze il
    livello si ricava dalla valutazione per competenza (Mansionario fase 3).
    ② Aggiunge una persona a una mansione del reparto. ③ Note del CAR per la
    qualità; la campagna si chiude quando il CAR ha finito. Ogni azione scrive uno
    scatto in ``AbilitazioneMacchinaStorico`` e sposta ``prossima_revisione``.

    Accesso: ``anagrafica.skillmatrix.manage``. Merito = CAR; la qualità avvia e
    sollecita (D18). Nessun dato sanitario: solo livelli e nomi di mansione.
    """
    from ..acl_bootstrap import PERM_SKM_MANAGE
    if not _check_skm_permission(request, PERM_SKM_MANAGE):
        messages.error(request, "Non hai i permessi per il refresh Skill Matrix.")
        return redirect("anagrafica:index")

    from urllib.parse import urlencode
    from django.utils import timezone
    from core.audit import log_action
    from ..models import CampagnaRefresh, CompetenzaSkm, LivelloSkm
    from ..services import mansionario_struttura as mstruttura
    from ..services import skillmatrix_refresh as refresh
    from ..services.mansionario_competenze import competenze as competenze_mansione

    reparto = (request.GET.get("reparto") or request.POST.get("reparto") or "").strip()
    reparti = refresh.reparti_con_mansioni()
    mansioni = refresh.mansioni_reparto(reparto) if reparto else []

    if request.method == "POST" and reparto:
        legacy_user = get_legacy_user(request.user)
        car_id = int(legacy_user.id) if legacy_user else None
        camp = refresh.apri_campagna(reparto, avviatore_ruolo=(request.POST.get("avviatore_ruolo") or "").strip())
        decisioni = {}
        for k, v in request.POST.items():
            if k.startswith("azione_"):
                ab_id = k[len("azione_"):]
                decisioni[ab_id] = {"azione": v, "livello": request.POST.get(f"livello_{ab_id}", "")}
        stats = refresh.applica_refresh(reparto=reparto, decisioni=decisioni, campagna=camp,
                                        car_legacy_id=car_id)
        # ② aggiunta (facoltativa): persona + mansione del reparto + livello.
        nl = (request.POST.get("nuovo_legacy") or "").strip()
        nm = (request.POST.get("nuova_mansione") or "").strip()
        nlv = (request.POST.get("nuovo_livello") or "").strip()
        agg = 0
        if nl or nm or nlv:
            mansione = next((m for m in mansioni if str(m.pk) == nm), None)
            if nl.isdigit() and mansione is not None and nlv:
                try:
                    mstruttura.assegna(mansione, legacy_anagrafica_id=int(nl), livello=nlv, user=request.user)
                    agg = 1
                except ValueError as exc:
                    messages.warning(request, f"Aggiunta non riuscita: {exc}")
            else:
                messages.warning(request, "Per aggiungere scegli persona, mansione e livello.")
        # ③ note del CAR per la qualità e chiusura.
        nota = (request.POST.get("nota_car") or "").strip()
        if nota:
            refresh.aggiungi_nota_campagna(camp, nota, autore=request.user.get_full_name() or request.user.get_username())
        chiusa = request.POST.get("chiudi_campagna") == "1"
        if chiusa:
            refresh.chiudi_campagna(camp)
        log_action(request, "skm_refresh", "anagrafica", {
            "reparto": reparto, "campagna": camp.pk, **{k: stats[k] for k in ("confermate", "modificate", "rimosse")},
            "aggiunte": agg, "nota": bool(nota), "chiusa": chiusa,
        })
        messages.success(
            request,
            f"Refresh salvato: {stats['confermate']} confermate, {stats['modificate']} modificate, "
            f"{stats['rimosse']} rimosse" + (f", {agg} aggiunta" if agg else "")
            + (". Campagna chiusa." if chiusa else "."),
        )
        return redirect(f"{reverse('anagrafica:skm_refresh')}?{urlencode({'reparto': reparto})}")

    oggi = timezone.localdate()
    abil = list(refresh.abilitazioni_reparto(reparto)) if reparto else []
    dip_rows = []
    try:
        dip_rows = fetch_anagrafica_rows(deduplicate=True)
    except Exception:
        logger.warning("Skill Matrix refresh: anagrafica legacy non disponibile", exc_info=True)
    dip_map = {int(r["id"]): r for r in dip_rows if r.get("id")}

    def _nome(lid):
        d = dip_map.get(lid, {})
        return naming.nome_completo(d.get("nome"), d.get("cognome")) or f"ID {lid}"

    con_competenze = {m.pk for m in mansioni if competenze_mansione(m).exists()}
    righe = [{
        "ab": a, "nome": _nome(a.legacy_anagrafica_id),
        "mansione": a.competenza.nome if a.competenza_id else (a.asset.name if a.asset_id else "—"),
        "per_competenze": a.competenza_id in con_competenze,
        "arretrata": bool(a.prossima_revisione and a.prossima_revisione < oggi),
    } for a in abil]
    campagna = (
        CampagnaRefresh.objects.filter(reparto=reparto, stato=CampagnaRefresh.STATO_APERTA).first()
        if reparto else None
    )
    from core.persone_tendine import cessati_anagrafica_ids

    from ..services.esterni import esterni_ids

    _cessati_opts = cessati_anagrafica_ids() | esterni_ids() if reparto else set()
    persone_opts = sorted(
        ({"id": int(r["id"]), "nome": naming.nome_completo(r.get("nome"), r.get("cognome"))}
         for r in dip_rows
         if r.get("attivo", True) and r.get("id") and int(r["id"]) not in _cessati_opts),
        key=lambda c: naming.chiave_testo(c["nome"]),
    ) if reparto else []

    return render(request, "anagrafica/pages/skm_refresh.html", {
        "reparto": reparto,
        "reparti": reparti,
        "righe": righe,
        "mansioni_reparto": [{"id": m.pk, "label": m.nome + (" (processo)" if m.tipo == CompetenzaSkm.TIPO_PROCESSO else "")}
                             for m in mansioni if m.attiva],
        "persone_opts": persone_opts,
        "campagna": campagna,
        "coerenza": refresh.coerenza_rischio_reparto(reparto) if reparto else None,
        "arretrati": sum(1 for r in righe if r["arretrata"]),
        "livelli": LivelloSkm.choices,
        "totale": len(righe),
    })


@login_required
def skm_scadenzario(request):
    """Scadenzario abilitazioni macchina per reparto (MOD.187).

    Mostra, per reparto, la prossima revisione, gli arretrati (non bloccanti) e lo
    stato campagna. La qualità "dà il via" al refresh (apre la campagna e avvisa il CAR:
    in-app + email) e può sollecitarlo; il merito della rivalutazione resta al CAR.
    Accesso: ``anagrafica.skillmatrix.manage``.
    """
    from ..acl_bootstrap import PERM_SKM_MANAGE
    if not _check_skm_permission(request, PERM_SKM_MANAGE):
        messages.error(request, "Non hai i permessi per lo scadenzario Skill Matrix.")
        return redirect("anagrafica:index")

    from django.utils import timezone
    from ..services import skillmatrix_refresh as refresh

    if request.method == "POST" and request.POST.get("azione") == "avvia":
        reparto = (request.POST.get("reparto") or "").strip()
        if reparto:
            legacy_user = get_legacy_user(request.user)
            _, created = refresh.avvia_refresh(
                reparto=reparto, avviatore_ruolo="Qualità",
                avviatore_legacy_id=int(legacy_user.id) if legacy_user else None)
            if created:
                messages.success(request, f"Refresh avviato per «{reparto}»: il caporeparto è stato avvisato.")
            else:
                messages.info(request, f"Il reparto «{reparto}» ha già una campagna di refresh aperta.")
        return redirect("anagrafica:skm_scadenzario")

    if request.method == "POST" and request.POST.get("azione") == "sollecita":
        reparto = (request.POST.get("reparto") or "").strip()
        if refresh.sollecita_car(reparto):
            messages.success(request, f"Sollecito inviato al caporeparto di «{reparto}».")
        else:
            messages.info(request, f"Il reparto «{reparto}» non ha una campagna di refresh aperta.")
        return redirect("anagrafica:skm_scadenzario")

    oggi = timezone.localdate()
    tutte = refresh.scadenzario_reparti(oggi=oggi)
    kpi = {
        "reparti_scaduti": sum(1 for r in tutte if r["stato"] == "scaduto"),
        "abil_scadute": sum(r["n_scadute"] for r in tutte),
        "campagne_aperte": sum(1 for r in tutte if r["campagna_aperta"]),
    }

    filtro_stato = (request.GET.get("stato") or "").strip()
    righe = [r for r in tutte if r["stato"] == filtro_stato] if filtro_stato in ("scaduto", "in_arrivo") else tutte
    # ?campagna=aperta: i reparti con refresh in corso (tessera «Campagne aperte»).
    filtro_campagna = (request.GET.get("campagna") or "").strip()
    if filtro_campagna == "aperta":
        righe = [r for r in righe if r["campagna_aperta"]]
    else:
        filtro_campagna = ""

    if request.GET.get("format") == "csv":
        resp = HttpResponse(content_type=CSV_CONTENT_TYPE)
        resp["Content-Disposition"] = 'attachment; filename="scadenzario_abilitazioni.csv"'
        resp.write(BOM)  # una volta sola: Excel riconosce l'UTF-8
        w = safe_csv_writer(resp, delimiter=";")
        w.writerow(["Reparto", "Prossima revisione", "Totali", "Scadute", "In arrivo", "Stato", "Campagna aperta"])
        for r in righe:
            w.writerow([
                r["reparto"],
                r["prossima_revisione"].strftime("%d/%m/%Y") if r["prossima_revisione"] else "",
                r["n_totali"], r["n_scadute"], r["n_in_arrivo"], r["stato"],
                "Sì" if r["campagna_aperta"] else "No",
            ])
        return resp

    return render(request, "anagrafica/pages/skm_scadenzario.html", {
        "oggi": oggi, "righe": righe, "kpi": kpi, "filtro_stato": filtro_stato,
        "filtro_campagna": filtro_campagna,
        "totale": len(righe),
    })


@login_required
def skm_copertura(request):
    """Verifica **copertura minima** (AS/EN 9100): soglie configurate vs abilitati
    operativi disponibili, con evidenza dei gap. Riuso del resolver skill matrix
    per gli asset (contando solo chi soddisfa i requisiti formali del Mansionario)
    e delle abilitazioni MPQ attive per i processi.

    Lettura: ``anagrafica.skillmatrix.view``. Aggiungi / modifica / elimina soglia
    (POST ``azione=salva|elimina``): ``anagrafica.skillmatrix.manage``.
    """
    from ..acl_bootstrap import PERM_SKM_MANAGE, PERM_SKM_VIEW
    if not _check_skm_permission(request, PERM_SKM_VIEW):
        messages.error(request, "Non hai i permessi per la Skill Matrix.")
        return redirect("anagrafica:index")

    from ..forms import SogliaCoperturaForm
    from ..models import SogliaCopertura

    puo_gestire = _check_skm_permission(request, PERM_SKM_MANAGE)
    form_soglia = None
    if request.method == "POST":
        if not puo_gestire:
            messages.error(request, "Non hai i permessi per gestire le soglie di copertura.")
            return redirect("anagrafica:skm_copertura")
        azione = request.POST.get("azione")
        soglia_id = (request.POST.get("soglia_id") or "").strip()
        soglia = get_object_or_404(SogliaCopertura, pk=int(soglia_id)) if soglia_id.isdigit() else None
        if azione == "elimina" and soglia is not None:
            nome = soglia.nome
            soglia.delete()
            _helpers._audit_safe(request, "skm_soglia_eliminata", "anagrafica", {"soglia_id": int(soglia_id), "nome": nome})
            messages.success(request, f"Soglia «{nome}» eliminata.")
            return redirect("anagrafica:skm_copertura")
        if azione == "salva":
            form_soglia = SogliaCoperturaForm(request.POST, instance=soglia)
            if form_soglia.is_valid():
                nuova = form_soglia.instance.pk is None
                obj = form_soglia.save()
                _helpers._audit_safe(request, "skm_soglia_creata" if nuova else "skm_soglia_modificata", "anagrafica",
                                     {"soglia_id": obj.pk, "nome": obj.nome, "minimo": obj.minimo_abilitati})
                messages.success(request, f"Soglia «{obj.nome}» {'aggiunta' if nuova else 'aggiornata'}.")
                return redirect("anagrafica:skm_copertura")
            messages.error(request, "Controlla i campi: la soglia non è stata salvata.")

    from ..services import skillmatrix_copertura as cov
    righe = cov.valuta_copertura()
    kpi = {
        "totali": len(righe),
        "scoperte": sum(1 for r in righe if r["coperta"] is False),
        "gap_totale": sum((r["gap"] or 0) for r in righe),
        "non_valutabili": sum(1 for r in righe if r["coperta"] is None),
    }
    # ?coperta=no|manuale: le righe delle tessere «Non coperte»/«Gap totale» e
    # «Ambiti manuali», con la stessa condizione del conteggio.
    filtro_coperta = (request.GET.get("coperta") or "").strip()
    if filtro_coperta == "no":
        righe_elenco = [r for r in righe if r["coperta"] is False]
    elif filtro_coperta == "manuale":
        righe_elenco = [r for r in righe if r["coperta"] is None]
    else:
        filtro_coperta, righe_elenco = "", righe
    return render(request, "anagrafica/pages/skm_copertura.html", {
        "righe": righe_elenco, "kpi": kpi, "filtro_coperta": filtro_coperta,
        "puo_gestire": puo_gestire,
        "form_soglia": form_soglia if form_soglia is not None else (SogliaCoperturaForm() if puo_gestire else None),
        "soglia_in_modifica": (request.POST.get("soglia_id") or "") if form_soglia is not None else "",
    })


@login_required
def skm_impostazioni(request):
    """Gestione del singleton ``SkillMatrixConfig`` (parametri Skill Matrix MOD.187).

    Governa "operativo" (soglia livello, CAR come riserva), il rischio uomo-solo,
    le cadenze continuità/refresh e le etichette della scala. Sola configurazione,
    nessun dato personale. Accesso: ``anagrafica.skillmatrix.manage``.
    """
    from ..acl_bootstrap import PERM_SKM_MANAGE
    if not impostazioni_o(request, "anagrafica", lambda r: _check_skm_permission(r, PERM_SKM_MANAGE)):
        messages.error(request, "Non hai i permessi per gestire la configurazione Skill Matrix.")
        return redirect("anagrafica:index")

    from ..forms import SkillMatrixConfigForm
    from ..models import SkillMatrixConfig

    config = SkillMatrixConfig.get_instance()
    if request.method == "POST":
        form = SkillMatrixConfigForm(request.POST, instance=config)
        if form.is_valid():
            form.save()
            messages.success(request, "Configurazione Skill Matrix aggiornata.")
            return redirect("anagrafica:skm_impostazioni")
        messages.error(request, "Controlla i campi: la configurazione non è stata salvata.")
    else:
        form = SkillMatrixConfigForm(instance=config)

    return render(request, "anagrafica/pages/skill_matrix_impostazioni.html", {
        "form": form,
        "config": config,
    })


@login_required
@require_POST
def qualifiche_allinea(request):
    """Riporta sulla scheda le qualifiche dei corsi già completati (completamenti precedenti al collegamento)."""
    if not _helpers._is_anagrafica_admin(request):
        messages.error(request, "Permesso negato.")
        return redirect("anagrafica:qualifiche_list")
    from ..services.formazione_qualifiche import allinea
    n = allinea(user=request.user)
    from core.audit import log_action
    log_action(request, "qualifiche_allinea_da_completamenti", "anagrafica", {"qualifiche": n})
    messages.success(request, f"{n} qualific{'a' if n == 1 else 'he'} riportat{'a' if n == 1 else 'e'} dai completamenti."
                     if n else "Niente da allineare: le schede riportano già le qualifiche dei corsi fatti.")
    return redirect("anagrafica:qualifiche_list")


@login_required
def qualifica_rinnova_pannello(request):
    """Pannello «Rinnova» / «Registra» di una qualifica (30/11/2026), dalle pagine dove si lavora.

    Scadenzario, Matrice qualifiche e «Per reparto» lo aprono a destra senza uscire dalla
    pagina; il salvataggio è quello della scheda persona (``dipendente_qualifica_add``,
    stesso permesso, stesso storico, attestato compreso) con il ritorno alla pagina di partenza.
    """
    if not _helpers._is_anagrafica_admin(request):
        return HttpResponseForbidden("Permesso negato")
    try:
        lid = int(request.GET.get("lid") or 0)
        tipo = get_object_or_404(TipoQualifica, pk=int(request.GET.get("tipo") or 0))
    except ValueError:
        return HttpResponseForbidden("Richiesta non valida")
    from django.utils import timezone

    from ..services import abilitazioni
    from ..services.requisiti import qualifiche_richieste

    oggi = timezone.localdate()
    corrente = abilitazioni.correnti([tipo.pk], [lid]).get((lid, tipo.pk))
    stato = abilitazioni.stato_di(corrente.data_scadenza, oggi) if corrente else abilitazioni.MANCANTE
    nome = _helpers._build_nomi_map().get(lid) or f"#{lid}"
    perche = qualifiche_richieste([lid], oggi).get(lid, {}).get(tipo.pk, [])
    return render(request, "anagrafica/partials/_qualifica_rinnova.html", {
        "lid": lid, "nome": nome, "tipo": tipo, "corrente": corrente, "stato": stato,
        "etichetta_stato": abilitazioni.ETICHETTE.get(stato, stato), "perche": perche,
        "oggi": oggi,
        "back": _helpers.back_sicuro(request, request.GET.get("back")) or "",
        "giorni_preavviso": GIORNI_PREAVVISO,
    })

def _abbina_attestati(files, righe):
    """Abbina i file caricati insieme ai partecipanti dal nome del file (cognome, poi nome).

    ``righe``: [(DipendenteQualifica, cognome, nome)]. Restituisce ({q.pk: file}, [file non abbinati]).
    Un file si abbina solo se il cognome (e, a parità, anche il nome) indica una persona sola.
    """
    import re

    def parole(testo):
        return {p for p in re.split(r"[^a-z0-9]+", (testo or "").casefold()) if len(p) > 1}

    abbinati, scartati = {}, []
    for f in files:
        nome_file = parole(f.name.rsplit(".", 1)[0])
        candidati = [r for r in righe if parole(r[1]) and parole(r[1]) <= nome_file]
        if len(candidati) > 1:
            candidati = [r for r in candidati if parole(r[2]) and parole(r[2]) <= nome_file]
        if len(candidati) == 1 and candidati[0][0].pk not in abbinati:
            abbinati[candidati[0][0].pk] = f
        else:
            scartati.append(f)
    return abbinati, scartati


@login_required
@require_POST
def qualifica_sessione_attestati(request, sessione_id: int):
    """Attestati della sessione di rinnovo (30/11/2026): uno per riga o tutti insieme.

    I file caricati insieme si abbinano dal nome (``_abbina_attestati``); quelli che non
    si abbinano restano fuori e si dicono. Ogni attestato passa da
    ``_upsert_dipendente_qualifica``: stesso storico e stessa verifica HR della scheda persona.
    """
    from pathlib import Path

    from core.upload_limits import DOCUMENT_MAX_BYTES, DOCUMENT_MAX_MB

    if not _helpers._qualifiche_can_edit(request):
        messages.error(request, "Permessi insufficienti.")
        return redirect("anagrafica:qualifica_sessione_detail", sessione_id=sessione_id)
    sess = get_object_or_404(QualificaSessione.objects.select_related("tipo"), pk=sessione_id)
    qualifiche = list(sess.qualifiche.all())
    anag = {int(r["id"]): r for r in fetch_anagrafica_rows(ids=[q.legacy_anagrafica_id for q in qualifiche])}
    righe = [(q, str(anag.get(q.legacy_anagrafica_id, {}).get("cognome") or ""),
              str(anag.get(q.legacy_anagrafica_id, {}).get("nome") or "")) for q in qualifiche]
    ammessi = {".pdf", ".jpg", ".jpeg", ".png", ".webp", ".heic", ".tif", ".tiff"}

    def valido(f):
        return Path(f.name or "").suffix.lower() in ammessi and f.size <= DOCUMENT_MAX_BYTES

    per_riga = {q.pk: request.FILES.get(f"doc_{q.pk}") for q in qualifiche if request.FILES.get(f"doc_{q.pk}")}
    insieme, scartati = _abbina_attestati([f for f in request.FILES.getlist("tutti") if valido(f)], righe)
    non_validi = [f.name for f in [*request.FILES.getlist("tutti"), *per_riga.values()] if not valido(f)]
    per_riga = {k: f for k, f in per_riga.items() if valido(f)}
    for k, f in insieme.items():
        per_riga.setdefault(k, f)
    salvati = 0
    for q in qualifiche:
        f = per_riga.get(q.pk)
        if f is None:
            continue
        _helpers._upsert_dipendente_qualifica(
            q.legacy_anagrafica_id, sess.tipo, q.data_conseguimento, q.data_scadenza,
            user=request.user, sessione=sess, documento=f, documento_nome=f.name,
        )
        salvati += 1
    if salvati:
        messages.success(request, f"Attestati salvati: {salvati}. Restano da verificare dall'HR come quelli della scheda persona.")
    if scartati:
        messages.warning(request, "Non abbinati (nome del file senza un cognome della sessione): "
                         + ", ".join(f.name for f in scartati[:8]) + ". Caricali sulla riga della persona.")
    if non_validi:
        messages.error(request, f"Scartati (usa PDF o immagine fino a {DOCUMENT_MAX_MB} MB): " + ", ".join(non_validi[:8]))
    if not (salvati or scartati or non_validi):
        messages.info(request, "Nessun attestato scelto.")
    return redirect("anagrafica:qualifica_sessione_detail", sessione_id=sessione_id)
