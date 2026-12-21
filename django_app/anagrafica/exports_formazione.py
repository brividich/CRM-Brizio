"""Export tabellari delle liste «Formazione» di anagrafica.

Le spec sono registrate all'import del modulo (vedi `anagrafica/exports.py`).

Ogni spec replica *fedelmente* filtri (nomi dei parametri GET e semantica) e
colonne visibili della pagina elenco corrispondente in `anagrafica/views.py`.
Nessun campo non mostrato a schermo viene esportato (dati HR → minimizzazione).
"""
from __future__ import annotations

from django.http import HttpRequest

from anagrafica.exports import ExportSpec, acl_gate, register  # noqa: F401

from core import naming


def _d(value) -> str:
    """Data in formato d-m-Y (come a schermo); stringa vuota se assente."""
    return value.strftime("%d-%m-%Y") if value else ""


def _si_no(value: bool) -> str:
    return "Si" if value else "No"


# ── Corsi ─────────────────────────────────────────────────────────────────────
# Stessi filtri e stesse righe di `views.formazione_corsi_list`: il queryset viene da
# `services.formazione_catalogo.corsi_filtrati` (q, piano, stato, attivi, obbligatorio, tipo,
# modo, rinnovo). «Obbligatorio» = regola unica del catalogo (`corsi_obbligatori`).

def _formazione_corsi_qs(request: HttpRequest, scope: str):
    from anagrafica.services.formazione_catalogo import corsi_filtrati

    qs, _f, _m = corsi_filtrati(request.GET if scope == "filtered" else {})
    return qs


def _formazione_corsi_rows(request: HttpRequest, scope: str) -> list[dict]:
    from anagrafica.services.formazione_catalogo import arricchisci_corso, corsi_obbligatori, etichetta_obbligo

    corsi = list(_formazione_corsi_qs(request, scope))
    obblighi = corsi_obbligatori([c.pk for c in corsi]) if corsi else {}
    rows: list[dict] = []
    for c in corsi:
        arricchisci_corso(c)
        rows.append({
            "codice": c.codice or "",
            "titolo": c.titolo or "",
            "piano": c.piano.nome if c.piano_id else "",
            "tipo": c.tipo.nome if c.tipo_id else "",
            "modi": ", ".join(e for _k, e in c.modi),
            "enti": ", ".join(c.enti_formatori),
            "stato": c.get_stato_display(),
            "durata_ore": c.durata_ore_teorica,
            "validita": c.validita_mesi if c.validita_mesi else "una tantum",
            "obbligatorio": etichetta_obbligo(obblighi.get(c.pk)) or "No",
        })
    return rows


def _formazione_corsi_filters(request: HttpRequest) -> str:
    from anagrafica.models import TrainingCourse, TrainingPlan

    parts: list[str] = []
    q_search = (request.GET.get("q") or "").strip()
    if q_search:
        parts.append(f'Ricerca: "{q_search}"')
    filtro_piano = (request.GET.get("piano") or "").strip()
    if filtro_piano:
        piano = TrainingPlan.objects.filter(pk=filtro_piano).first() if filtro_piano.isdigit() else None
        parts.append(f"Piano: {piano.nome if piano else filtro_piano}")
    filtro_stato = (request.GET.get("stato") or "").strip()
    labels = dict(TrainingCourse.STATO_CHOICES)
    if filtro_stato in labels:
        parts.append(f"Stato: {labels[filtro_stato]}")
    filtro_obbligatorio = (request.GET.get("obbligatorio") or "").strip()
    if filtro_obbligatorio == "1":
        parts.append("Solo obbligatori")
    elif filtro_obbligatorio == "0":
        parts.append("Solo facoltativi")
    if request.GET.get("attivi") == "1":
        parts.append("Solo attivi")
    filtro_tipo = (request.GET.get("tipo") or "").strip()
    if filtro_tipo == "nessuno":
        parts.append("Senza tipo")
    elif filtro_tipo.isdigit():
        from anagrafica.models_formazione import TrainingCourseType
        tipo = TrainingCourseType.objects.filter(pk=int(filtro_tipo)).first()
        parts.append(f"Tipo: {tipo.nome if tipo else filtro_tipo}")
    from anagrafica.services.formazione_catalogo import MODI_CORSO
    modo = dict((k, e) for k, e, _m in MODI_CORSO).get((request.GET.get("modo") or "").strip())
    if modo:
        parts.append(f"Come si fa: {modo}")
    if request.GET.get("rinnovo") == "1":
        parts.append("Una tantum da rivedere")
    return " · ".join(parts)


register(ExportSpec(
    key="formazione_corsi",
    title="Corsi formativi",
    sheet_title="Corsi",
    columns=[
        ("Codice", "codice"),
        ("Titolo", "titolo"),
        ("Piano", "piano"),
        ("Tipo", "tipo"),
        ("Come si fa", "modi"),
        ("Ente", "enti"),
        ("Stato", "stato"),
        ("Durata (h)", "durata_ore"),
        ("Validità (mesi)", "validita"),
        ("Obbligatorio", "obbligatorio"),
    ],
    dataset=_formazione_corsi_rows,
    filters_label=_formazione_corsi_filters,
    permission=acl_gate("/anagrafica/formazione/corsi/"),
))


# ── Sessioni ──────────────────────────────────────────────────────────────────
# Filtri di `views.formazione_sessioni_list`: q (codice_sessione|corso.titolo|sede),
# corso, stato, anno (anno di data_inizio).

def _formazione_sessioni_qs(request: HttpRequest, scope: str):
    from django.db.models import Q

    from anagrafica.models import TrainingSession

    qs = TrainingSession.objects.select_related("corso", "corso__piano", "docente").all()
    if scope == "filtered":
        filtro_corso = (request.GET.get("corso") or "").strip()
        filtro_stato = (request.GET.get("stato") or "").strip()
        filtro_anno = (request.GET.get("anno") or "").strip()
        q_search = (request.GET.get("q") or "").strip()
        if filtro_corso:
            try:
                qs = qs.filter(corso_id=int(filtro_corso))
            except (TypeError, ValueError):
                pass
        if filtro_stato:
            qs = qs.filter(stato=filtro_stato)
        if filtro_anno:
            try:
                qs = qs.filter(data_inizio__year=int(filtro_anno))
            except (TypeError, ValueError):
                pass
        if q_search:
            qs = qs.filter(
                Q(codice_sessione__icontains=q_search) | Q(codice_precedente__icontains=q_search)
                | Q(corso__titolo__icontains=q_search)
                | Q(sede__icontains=q_search)
            )
    return qs.order_by("-data_inizio")


def _formazione_sessioni_rows(request: HttpRequest, scope: str) -> list[dict]:
    rows: list[dict] = []
    for s in _formazione_sessioni_qs(request, scope):
        docente = (s.docente_nome or "").strip() or (s.docente.nome if s.docente_id else "")
        rows.append({
            "codice": s.codice_sessione or "",
            "corso": s.corso.titolo if s.corso_id else "",
            "piano": s.corso.piano.nome if (s.corso_id and s.corso.piano_id) else "",
            "inizio": _d(s.data_inizio),
            "fine": _d(s.data_fine),
            "stato": s.get_stato_display(),
            "modalita": s.get_modalita_display(),
            "docente": docente,
        })
    return rows


def _formazione_sessioni_filters(request: HttpRequest) -> str:
    from anagrafica.models import TrainingCourse, TrainingSession

    parts: list[str] = []
    q_search = (request.GET.get("q") or "").strip()
    if q_search:
        parts.append(f'Ricerca: "{q_search}"')
    filtro_corso = (request.GET.get("corso") or "").strip()
    if filtro_corso:
        corso = TrainingCourse.objects.filter(pk=filtro_corso).first() if filtro_corso.isdigit() else None
        parts.append(f"Corso: {corso.titolo if corso else filtro_corso}")
    filtro_stato = (request.GET.get("stato") or "").strip()
    labels = dict(TrainingSession.STATO_CHOICES)
    if filtro_stato in labels:
        parts.append(f"Stato: {labels[filtro_stato]}")
    filtro_anno = (request.GET.get("anno") or "").strip()
    if filtro_anno:
        parts.append(f"Anno: {filtro_anno}")
    return " · ".join(parts)


register(ExportSpec(
    key="formazione_sessioni",
    title="Sessioni formative",
    sheet_title="Sessioni",
    columns=[
        ("Codice", "codice"),
        ("Corso", "corso"),
        ("Piano", "piano"),
        ("Inizio", "inizio"),
        ("Fine", "fine"),
        ("Stato", "stato"),
        ("Modalità", "modalita"),
        ("Docente", "docente"),
    ],
    dataset=_formazione_sessioni_rows,
    filters_label=_formazione_sessioni_filters,
    permission=acl_gate("/anagrafica/formazione/sessioni/"),
))


# ── Piani formativi ───────────────────────────────────────────────────────────
# Filtri di `views.formazione_piani_list`: stato, categoria.

def _formazione_piani_rows(request: HttpRequest, scope: str) -> list[dict]:
    from django.db.models import Count

    from anagrafica.models import TrainingPlan

    qs = TrainingPlan.objects.all()
    if scope == "filtered":
        filtro_stato = (request.GET.get("stato") or "").strip()
        filtro_cat = (request.GET.get("categoria") or "").strip()
        if filtro_stato:
            qs = qs.filter(stato=filtro_stato)
        if request.GET.get("attivi") == "1":
            qs = qs.filter(is_active=True)
        if filtro_cat:
            qs = qs.filter(categoria=filtro_cat)

    rows: list[dict] = []
    for p in qs.order_by("nome").annotate(n_corsi=Count("corsi")):
        rows.append({
            "codice": p.codice or "",
            "nome": p.nome or "",
            "categoria": p.get_categoria_display(),
            "stato": p.get_stato_display(),
            "n_corsi": p.n_corsi,
            "provider": _si_no(p.provider_esterno),
        })
    return rows


def _formazione_piani_filters(request: HttpRequest) -> str:
    from anagrafica.models import TrainingPlan

    parts: list[str] = []
    filtro_stato = (request.GET.get("stato") or "").strip()
    stati = dict(TrainingPlan.STATO_CHOICES)
    if filtro_stato in stati:
        parts.append(f"Stato: {stati[filtro_stato]}")
    filtro_cat = (request.GET.get("categoria") or "").strip()
    categorie = dict(TrainingPlan.CATEGORIA_CHOICES)
    if filtro_cat in categorie:
        parts.append(f"Categoria: {categorie[filtro_cat]}")
    return " · ".join(parts)


register(ExportSpec(
    key="formazione_piani",
    title="Piani formativi",
    sheet_title="Piani",
    columns=[
        ("Codice", "codice"),
        ("Nome", "nome"),
        ("Categoria", "categoria"),
        ("Stato", "stato"),
        ("Corsi", "n_corsi"),
        ("Provider esterno", "provider"),
    ],
    dataset=_formazione_piani_rows,
    filters_label=_formazione_piani_filters,
    permission=acl_gate("/anagrafica/formazione/piani/"),
))


# ── Docenti / Formatori ───────────────────────────────────────────────────────
# Filtri di `views.formazione_istruttori_list`: q (nome|ragione_sociale|azienda),
# tipo, azienda (id o "NESSUNA").
# Email/telefono sono già visibili a schermo (contatti professionali del docente).

def _formazione_istruttori_rows(request: HttpRequest, scope: str) -> list[dict]:
    from django.db.models import Q

    from anagrafica.models import TrainingInstructor

    qs = TrainingInstructor.objects.select_related("azienda")
    if scope == "filtered":
        filtro_tipo = (request.GET.get("tipo") or "").strip()
        q_search = (request.GET.get("q") or "").strip()
        filtro_azienda = (request.GET.get("azienda") or "").strip()
        if filtro_tipo:
            qs = qs.filter(tipo=filtro_tipo)
        if q_search:
            qs = qs.filter(
                Q(nome__icontains=q_search)
                | Q(ragione_sociale__icontains=q_search)
                | Q(azienda__nome__icontains=q_search)
            )
        if filtro_azienda == "NESSUNA":
            qs = qs.filter(azienda__isnull=True)
        elif filtro_azienda.isdigit():
            qs = qs.filter(azienda_id=int(filtro_azienda))

    rows: list[dict] = []
    for i in qs.order_by("nome"):
        rows.append({
            "nome": i.nome or "",
            "tipo": i.get_tipo_display(),
            "azienda": i.azienda.nome if i.azienda_id else "",
            "ragione_sociale": i.ragione_sociale or "",
            "email": i.email or "",
            "telefono": i.telefono or "",
            "attivo": _si_no(i.is_active),
        })
    return rows


def _formazione_istruttori_filters(request: HttpRequest) -> str:
    from anagrafica.models import TrainingInstructor

    parts: list[str] = []
    q_search = (request.GET.get("q") or "").strip()
    if q_search:
        parts.append(f'Ricerca: "{q_search}"')
    filtro_tipo = (request.GET.get("tipo") or "").strip()
    labels = dict(TrainingInstructor.TIPO_CHOICES)
    if filtro_tipo in labels:
        parts.append(f"Tipo: {labels[filtro_tipo]}")
    filtro_azienda = (request.GET.get("azienda") or "").strip()
    if filtro_azienda == "NESSUNA":
        parts.append("Azienda formativa: nessuna")
    elif filtro_azienda.isdigit():
        from anagrafica.models import TrainingProvider

        az = TrainingProvider.objects.filter(pk=int(filtro_azienda)).first()
        if az:
            parts.append(f"Azienda formativa: {az.nome}")
    return " · ".join(parts)


register(ExportSpec(
    key="formazione_istruttori",
    title="Docenti / Formatori",
    sheet_title="Docenti",
    columns=[
        ("Nome", "nome"),
        ("Tipo", "tipo"),
        ("Azienda formativa", "azienda"),
        ("Ragione sociale (libera)", "ragione_sociale"),
        ("Email", "email"),
        ("Telefono", "telefono"),
        ("Attivo", "attivo"),
    ],
    dataset=_formazione_istruttori_rows,
    filters_label=_formazione_istruttori_filters,
    permission=acl_gate("/anagrafica/formazione/istruttori/"),
))


# ── Chi ci ha formato (enti di formazione) ────────────────────────────────────
# Filtri di `views.formazione_enti_report`: dal/al (ISO). Lo scope "full" ignora
# il periodo: è lo storico completo per ente.

def _periodo_export(request: HttpRequest, scope: str):
    from datetime import date as _date

    if scope != "filtered":
        return None, None

    def _parse(nome: str):
        raw = (request.GET.get(nome) or "").strip()
        if not raw:
            return None
        try:
            return _date.fromisoformat(raw)
        except ValueError:
            return None

    dal, al = _parse("dal"), _parse("al")
    if dal and al and dal > al:
        dal, al = al, dal
    return dal, al


def _formazione_enti_rows(request: HttpRequest, scope: str) -> list[dict]:
    from anagrafica.services.formazione_enti import riepilogo_enti

    dal, al = _periodo_export(request, scope)
    rows: list[dict] = []
    for r in riepilogo_enti(dal=dal, al=al):
        ente = r["ente"]
        rows.append({
            "ente": ente.nome,
            "partita_iva": ente.partita_iva or "",
            "accreditamento": ente.accreditamento or "",
            "attiva": _si_no(ente.is_active),
            "n_docenti": r["n_docenti"],
            "n_sessioni": r["n_sessioni"],
            "n_corsi": r["n_corsi"],
            "ore": r["ore"],
            "discenti": r["discenti"],
            "ultima_data": r["ultima_data"].strftime("%d-%m-%Y") if r["ultima_data"] else "",
        })
    return rows


def _formazione_enti_filters(request: HttpRequest) -> str:
    parts: list[str] = []
    dal = (request.GET.get("dal") or "").strip()
    al = (request.GET.get("al") or "").strip()
    if dal:
        parts.append(f"Dal: {dal}")
    if al:
        parts.append(f"Al: {al}")
    return " · ".join(parts)


register(ExportSpec(
    key="formazione_enti",
    title="Chi ci ha formato - Enti di formazione",
    sheet_title="Enti formativi",
    columns=[
        ("Ente", "ente"),
        ("P. IVA / C.F.", "partita_iva"),
        ("Accreditamento", "accreditamento"),
        ("Attiva", "attiva"),
        ("Docenti", "n_docenti"),
        ("Edizioni", "n_sessioni"),
        ("Corsi", "n_corsi"),
        ("Ore", "ore"),
        ("Iscritti", "discenti"),
        ("Ultima erogazione", "ultima_data"),
    ],
    dataset=_formazione_enti_rows,
    filters_label=_formazione_enti_filters,
    permission=acl_gate("/anagrafica/formazione/istruttori/"),
))


# ── Monte ore CCNL (diritto soggettivo alla formazione) ──────────────────────
# Filtri di `views.formazione_ccnl_dashboard`: reparto, stato, q (nome), al
# (istantanea; default oggi). Stessa finestra scorrevole di 3 anni della pagina.

def _formazione_ccnl_rows(request: HttpRequest, scope: str) -> list[dict]:
    from datetime import date as _date

    from anagrafica.services.formazione_ccnl import MONTE_ORE_TARGET, righe_dipendenti

    al_param = None
    if scope == "filtered":
        raw = (request.GET.get("al") or "").strip()
        if raw:
            try:
                al_param = _date.fromisoformat(raw)
            except ValueError:
                al_param = None
        filtro_reparto = (request.GET.get("reparto") or "").strip()
        filtro_stato = (request.GET.get("stato") or "").strip()
        filtro_q = (request.GET.get("q") or "").strip()
    else:
        filtro_reparto = filtro_stato = filtro_q = ""

    _, _, _, righe = righe_dipendenti(
        al=al_param, filtro_reparto=filtro_reparto, filtro_stato=filtro_stato, filtro_q=filtro_q,
    )
    rows: list[dict] = []
    for r in righe:
        rows.append({
            "nome": r["nome"],
            "reparto": r["reparto"],
            "mansione": r["mansione"],
            "ore_facoltative": r["ore_facoltative"],
            "monte_ore_target": MONTE_ORE_TARGET,
            "ore_obbligatorie": r["ore_obbligatorie"],
            "stato": r["stato"],
            "ultima_data": _d(r["ultima_data"]),
        })
    return rows


def _formazione_ccnl_filters(request: HttpRequest) -> str:
    parts: list[str] = []
    reparto = (request.GET.get("reparto") or "").strip()
    stato = (request.GET.get("stato") or "").strip()
    q = (request.GET.get("q") or "").strip()
    al = (request.GET.get("al") or "").strip()
    if reparto:
        parts.append(f"Reparto: {reparto}")
    if stato:
        parts.append(f"Stato: {stato}")
    if q:
        parts.append(f"Ricerca: {q}")
    if al:
        parts.append(f"Istantanea al: {al}")
    return " · ".join(parts)


register(ExportSpec(
    key="formazione_ccnl",
    title="Monte ore CCNL - Diritto alla formazione",
    sheet_title="Monte ore CCNL",
    columns=[
        ("Dipendente", "nome"),
        ("Reparto", "reparto"),
        ("Mansione", "mansione"),
        ("Ore facoltative (periodo)", "ore_facoltative"),
        ("Target CCNL (h/3 anni)", "monte_ore_target"),
        ("Ore sicurezza (periodo)", "ore_obbligatorie"),
        ("Stato", "stato"),
        ("Ultimo corso", "ultima_data"),
    ],
    dataset=_formazione_ccnl_rows,
    filters_label=_formazione_ccnl_filters,
    permission=acl_gate("/anagrafica/formazione/monte-ore-ccnl/"),
))


# ── Scadenzario formazione ────────────────────────────────────────────────────
# Filtri di `views.formazione_scadenzario`: stato, corso, q (nome dipendente).
# Senza `stato` la lista mostra solo scaduti / in scadenza / mai frequentati:
# lo scope "filtered" replica questo default, lo scope "full" esporta tutto.

def _nomi_dipendenti() -> dict[int, str]:
    """{legacy_anagrafica_id: 'Cognome Nome'} — come `views._build_nomi_map`."""
    nomi: dict[int, str] = {}
    try:
        from core.legacy_models import AnagraficaDipendente

        for r in AnagraficaDipendente.objects.values("id", "cognome", "nome"):
            try:
                lid = int(r.get("id") or 0)
            except (TypeError, ValueError):
                continue
            cognome = (r.get("cognome") or "").strip()
            nome = (r.get("nome") or "").strip()
            nomi[lid] = naming.nome_completo(nome, cognome) or f"#{lid}"
    except Exception:  # tabella legacy non disponibile: si degrada su "#id"
        return {}
    return nomi


def _formazione_scadenzario_rows(request: HttpRequest, scope: str) -> list[dict]:
    from anagrafica.models import TrainingDeadline

    qs = (
        TrainingDeadline.objects
        .select_related("corso", "corso__piano")
        .order_by("stato_scadenza", "data_scadenza", "legacy_anagrafica_id")
    )
    from anagrafica.views import _helpers as _h

    # Ambito del ruolo (propri/team/tutti), come la pagina.
    qs = _h._filtra_ambito(qs, _h._ambito_visibili(request))
    nomi_map = _nomi_dipendenti()

    if scope == "filtered":
        filtro_stato = (request.GET.get("stato") or "").strip()
        filtro_corso = (request.GET.get("corso") or "").strip()
        filtro_q = (request.GET.get("q") or "").strip()
        from anagrafica.services import centro_filtro

        from anagrafica.services.training_deadline_service import filtra_stato_scadenze

        qs = centro_filtro.leggi(request).applica(qs)
        qs = filtra_stato_scadenze(qs, filtro_stato, request.GET.get("obbligatori", "1") != "0")  # default come la pagina
        filtro_dipendente = (request.GET.get("dipendente") or "").strip()
        if filtro_dipendente.isdigit():
            qs = qs.filter(legacy_anagrafica_id=int(filtro_dipendente))
        if filtro_corso:
            try:
                qs = qs.filter(corso_id=int(filtro_corso))
            except (TypeError, ValueError):
                pass
        if filtro_q:
            q_lower = filtro_q.lower()
            matched = [lid for lid, nome in nomi_map.items() if q_lower in nome.lower()]
            qs = qs.filter(legacy_anagrafica_id__in=matched)

    rows: list[dict] = []
    for s in qs:
        corso = s.corso
        rows.append({
            "dipendente": nomi_map.get(s.legacy_anagrafica_id, f"#{s.legacy_anagrafica_id}"),
            "corso": f"[{corso.codice}] {corso.titolo}" if corso else "",
            "piano": corso.piano.nome if (corso and corso.piano_id) else "",
            "scadenza": _d(s.data_scadenza),
            "stato": s.get_stato_scadenza_display(),
            "obbligatorio": _si_no(s.is_required),
        })
    return rows


def _formazione_scadenzario_filters(request: HttpRequest) -> str:
    from anagrafica.models import TrainingCourse, TrainingDeadline

    parts: list[str] = []
    filtro_stato = (request.GET.get("stato") or "").strip()
    labels = dict(TrainingDeadline.STATO_SCADENZA_CHOICES)
    from anagrafica.services.training_deadline_service import STATO_MANCANTE, STATO_MANCANTE_LABEL

    if filtro_stato in labels:
        parts.append(f"Stato: {labels[filtro_stato]}")
    elif filtro_stato == STATO_MANCANTE:
        parts.append(f"Stato: {STATO_MANCANTE_LABEL}")
    else:
        parts.append("Scaduti + in scadenza + mai frequentati")
    if request.GET.get("obbligatori", "1") != "0":
        parts.append("Solo obbligatori")
    filtro_corso = (request.GET.get("corso") or "").strip()
    if filtro_corso:
        corso = TrainingCourse.objects.filter(pk=filtro_corso).first() if filtro_corso.isdigit() else None
        parts.append(f"Corso: {corso.codice if corso else filtro_corso}")
    filtro_q = (request.GET.get("q") or "").strip()
    if filtro_q:
        parts.append(f'Ricerca: "{filtro_q}"')
    from anagrafica.services import centro_filtro

    centro = centro_filtro.leggi(request).etichetta
    if centro:
        parts.append(centro)
    return " · ".join(parts)


register(ExportSpec(
    key="formazione_scadenzario",
    title="Scadenzario formazione",
    sheet_title="Scadenzario",
    columns=[
        ("Dipendente", "dipendente"),
        ("Corso", "corso"),
        ("Piano", "piano"),
        ("Scadenza", "scadenza"),
        ("Stato", "stato"),
        ("Obbligatorio", "obbligatorio"),
    ],
    dataset=_formazione_scadenzario_rows,
    filters_label=_formazione_scadenzario_filters,
    permission=acl_gate("/anagrafica/formazione/scadenzario/"),
))


# ── Copertura / gap formativo ─────────────────────────────────────────────────
# Filtri di `views.formazione_copertura`: reparto, corso, stato. Stesso servizio
# `services.training_eligibility.righe_gap_formativo` della pagina: nessuna
# doppia implementazione della logica di idoneità/pertinenza.

def _formazione_copertura_rows(request: HttpRequest, scope: str) -> list[dict]:
    from anagrafica.services.copertura_reparti import mostra_valido, vista_valida
    from anagrafica.services.training_eligibility import righe_gap_formativo

    if scope == "filtered":
        filtro_reparto = (request.GET.get("reparto") or "").strip()
        filtro_corso = (request.GET.get("corso") or "").strip()
        filtro_stato = (request.GET.get("stato") or "").strip()
    else:
        filtro_reparto = filtro_corso = filtro_stato = ""

    from anagrafica.views import _helpers as _h

    _, _, righe = righe_gap_formativo(
        filtro_reparto=filtro_reparto, filtro_corso=filtro_corso, filtro_stato=filtro_stato,
        visibili=_h._ambito_visibili(request), vista=vista_valida(request.GET.get("vista")),
        mostra=mostra_valido(request.GET.get("mostra")),
    )
    rows: list[dict] = []
    for r in righe:
        rows.append({
            "dipendente": r["nome"],
            "reparto": r["reparto"],
            "mansione": r["mansione"],
            "corso": f"[{r['corso'].codice}] {r['corso'].titolo}",
            "stato": r["stato_label"],
            "completato": _d(r["completato"]),
            "scadenza": _d(r["data_scadenza"]),
        })
    return rows


def _formazione_copertura_filters(request: HttpRequest) -> str:
    from anagrafica.services.copertura_reparti import MOSTRA, VISTE, mostra_valido, vista_valida

    parts: list[str] = [f"Corsi: {dict(VISTE)[vista_valida(request.GET.get('vista'))]}",
                        dict(MOSTRA)[mostra_valido(request.GET.get("mostra"))]]
    reparto = (request.GET.get("reparto") or "").strip()
    corso = (request.GET.get("corso") or "").strip()
    stato = (request.GET.get("stato") or "").strip()
    if reparto:
        parts.append(f"Reparto: {reparto}")
    if corso:
        parts.append(f"Corso: {corso}")
    if stato:
        parts.append(f"Stato: {stato}")
    return " · ".join(parts)


register(ExportSpec(
    key="formazione_copertura",
    title="Copertura formativa",
    sheet_title="Copertura",
    columns=[
        ("Dipendente", "dipendente"),
        ("Reparto", "reparto"),
        ("Mansione", "mansione"),
        ("Corso", "corso"),
        ("Stato", "stato"),
        ("Fatto il", "completato"),
        ("Scadenza", "scadenza"),
    ],
    dataset=_formazione_copertura_rows,
    filters_label=_formazione_copertura_filters,
    permission=acl_gate("/anagrafica/formazione/copertura/"),
))


# ── Fattori di rischio ────────────────────────────────────────────────────────
# `views.fattori_rischio_list` non ha filtri GET: la lista è completa.

def _fattori_rischio_rows(request: HttpRequest, scope: str) -> list[dict]:
    from django.db.models import Count

    from anagrafica.models import FattoreRischio

    qs = (
        FattoreRischio.objects
        .annotate(
            n_categorie=Count("categorie_corso", distinct=True),
            n_esposizioni=Count("esposizioni", distinct=True),
        )
        .order_by("categoria", "nome")
    )
    rows: list[dict] = []
    for f in qs:
        rows.append({
            "codice": f.codice or "",
            "nome": f.nome or "",
            "categoria": f.get_categoria_display(),
            "period_form": f.periodicita_formazione_mesi or "",
            "period_sorv": f.periodicita_sorveglianza_mesi or "",
            "req_form": _si_no(f.richiede_formazione),
            "req_med": _si_no(f.richiede_visita_medica),
            "req_dpi": _si_no(f.richiede_dpi),
            "n_categorie": f.n_categorie,
            "n_esposizioni": f.n_esposizioni,
            "attivo": _si_no(f.is_active),
        })
    return rows


register(ExportSpec(
    key="fattori_rischio",
    title="Fattori di rischio",
    sheet_title="Fattori rischio",
    columns=[
        ("Codice", "codice"),
        ("Nome", "nome"),
        ("Categoria", "categoria"),
        ("Formazione (mesi)", "period_form"),
        ("Sorveglianza (mesi)", "period_sorv"),
        ("Richiede formazione", "req_form"),
        ("Richiede visita medica", "req_med"),
        ("Richiede DPI", "req_dpi"),
        ("Categorie collegate", "n_categorie"),
        ("Esposizioni", "n_esposizioni"),
        ("Attivo", "attivo"),
    ],
    dataset=_fattori_rischio_rows,
    permission=acl_gate("/anagrafica/formazione/rischi/fattori/"),
))


# ── Categorie corso ───────────────────────────────────────────────────────────
# `views.categorie_corso_list` non ha filtri GET: la lista è completa.

def _categorie_corso_rows(request: HttpRequest, scope: str) -> list[dict]:
    from django.db.models import Count

    from anagrafica.models import CategoriaCorso

    qs = (
        CategoriaCorso.objects
        .prefetch_related("fattori_rischio")
        .annotate(n_corsi=Count("corsi", distinct=True))
        .order_by("nome")
    )
    rows: list[dict] = []
    for c in qs:
        rows.append({
            "codice": c.codice or "",
            "nome": c.nome or "",
            "descrizione": c.descrizione or "",
            "fattori": ", ".join(f.codice for f in c.fattori_rischio.all()),
            "n_corsi": c.n_corsi,
            "attivo": _si_no(c.is_active),
        })
    return rows


register(ExportSpec(
    key="categorie_corso",
    title="Categorie corso",
    sheet_title="Categorie corso",
    columns=[
        ("Codice", "codice"),
        ("Nome", "nome"),
        ("Descrizione", "descrizione"),
        ("Fattori collegati", "fattori"),
        ("Corsi", "n_corsi"),
        ("Attivo", "attivo"),
    ],
    dataset=_categorie_corso_rows,
    permission=acl_gate("/anagrafica/formazione/rischi/categorie/"),
))


# ── Esposizioni a rischio ─────────────────────────────────────────────────────
# `views.esposizioni_rischio_list` non ha filtri GET: la lista è completa.

def _esposizioni_rischio_rows(request: HttpRequest, scope: str) -> list[dict]:
    from anagrafica.models import EsposizioneRischio

    qs = (
        EsposizioneRischio.objects
        .select_related("fattore", "mansione", "area")
        .order_by("fattore__categoria", "fattore__nome", "mansione__nome", "area__nome")
    )
    rows: list[dict] = []
    for e in qs:
        rows.append({
            "fattore": f"[{e.fattore.codice}] {e.fattore.nome}" if e.fattore_id else "",
            "categoria": e.fattore.get_categoria_display() if e.fattore_id else "",
            "mansione": e.mansione.nome if e.mansione_id else "",
            "area": e.area.nome if e.area_id else "",
            "note": e.note or "",
            "attivo": _si_no(e.is_active),
        })
    return rows


register(ExportSpec(
    key="esposizioni_rischio",
    title="Esposizioni a rischio",
    sheet_title="Esposizioni",
    columns=[
        ("Fattore", "fattore"),
        ("Categoria fattore", "categoria"),
        ("Mansione", "mansione"),
        ("Area", "area"),
        ("Note", "note"),
        ("Attivo", "attivo"),
    ],
    dataset=_esposizioni_rischio_rows,
    permission=acl_gate("/anagrafica/formazione/rischi/esposizioni/"),
))


# ── Formazione del giorno ─────────────────────────────────────────────────────
# Stessi filtri della pagina `views_formazione_giorno.formazione_giorno` (dal, al, reparto, corso,
# canale, esito, persona); stesse colonne di `formazione_giorno.COLONNE_EXCEL` (mail); «tutto» = periodo predefinito senza filtri. Gate: permesso dedicato della pagina.

def _formazione_giorno_rows(request: HttpRequest, scope: str) -> list[dict]:
    from anagrafica.views_formazione_giorno import righe_filtrate

    _f, righe = righe_filtrate(request.GET if scope == "filtered" else {})
    return [{
        "giorno": _d(r.giorno), "persona": r.nome, "reparto": r.reparto,
        "corso": f"{r.corso_codice} {r.corso_titolo}".strip(), "canale": r.canale_label,
        "orario": r.orario, "minuti": r.minuti if r.minuti is not None else "",
        "esito": r.esito_label, "punteggio": r.punteggio_label, "tentativi": r.tentativi or "", "note": r.nota,
    } for r in righe]


def _formazione_giorno_filters(request: HttpRequest) -> str:
    from anagrafica.services.formazione_giorno import CANALI, GRUPPI, etichetta_periodo
    from anagrafica.views_formazione_giorno import filtri

    f = filtri(request.GET)
    parts = [etichetta_periodo(f["dal"], f["al"])]
    if f["reparto"]:
        parts.append(f"Reparto: {f['reparto']}")
    if f["corso_id"]:
        from anagrafica.models_formazione import TrainingCourse
        corso = TrainingCourse.objects.filter(pk=f["corso_id"]).only("titolo").first()
        parts.append(f"Corso: {corso.titolo if corso else f['corso_id']}")
    if f["canale"]:
        parts.append(f"Come: {CANALI[f['canale']]}")
    if f["esito"]:
        parts.append(f"Esito: {GRUPPI[f['esito']]}")
    if f["persona"]:
        parts.append(f"Persona: {f['persona']}")
    return " · ".join(parts)


def _formazione_giorno_permesso(request: HttpRequest) -> bool:
    from anagrafica.views_formazione_giorno import puo_vedere_formazione_giorno

    return puo_vedere_formazione_giorno(request)


register(ExportSpec(
    key="formazione_giorno",
    title="Formazione del giorno",
    sheet_title="Formazione del giorno",
    columns=[
        ("Giorno", "giorno"),
        ("Persona", "persona"),
        ("Reparto", "reparto"),
        ("Corso", "corso"),
        ("Esito", "esito"),
        ("Punteggio", "punteggio"),
        ("Tentativi", "tentativi"),
        ("Come", "canale"),
        ("Orario", "orario"),
        ("Minuti", "minuti"),
        ("Note", "note"),
    ],
    dataset=_formazione_giorno_rows,
    permission=_formazione_giorno_permesso,
    filters_label=_formazione_giorno_filters,
))


# ── Attestati sicurezza (Salute e sicurezza, ISO 45001) ──────────────────────
# Stessi filtri di `views_attestati_sicurezza.attestati_sicurezza`: q, corso, reparto, stato, senza, ex.

def _sicurezza_attestati_rows(request: HttpRequest, scope: str) -> list[dict]:
    from anagrafica.services import attestati_sicurezza as svc

    filtri = svc.Filtri.da_request(request) if scope == "filtered" else svc.Filtri()
    return [{
        "dipendente": r["nome"], "reparto": r["reparto"], "corso": r["corso"], "codice": r["codice"],
        "data": r["data"].strftime("%d/%m/%Y") if r["data"] else "",
        "scadenza": r["scadenza"].strftime("%d/%m/%Y") if r["scadenza"] else "",
        "stato": r["stato_label"], "ente": r["ente"], "numero": r["numero"],
        "attestato": "Sì" if r["doc_id"] else ("Manca" if r["record_id"] else "Corso da frequentare"),
    } for r in svc.righe(filtri)]


def _sicurezza_attestati_filters(request: HttpRequest) -> str:
    from anagrafica.services import attestati_sicurezza as svc

    nomi = {c["id"]: c["titolo"] for c in svc.corsi_sicurezza().values("id", "titolo")}
    return svc.Filtri.da_request(request).etichetta(nomi)


def _sicurezza_attestati_permesso(request: HttpRequest) -> bool:
    from anagrafica.views import _helpers

    return acl_gate("/anagrafica/sicurezza/attestati/")(request) and _helpers._can_view_formazione(request)


register(ExportSpec(
    key="sicurezza_attestati",
    title="Attestati sicurezza",
    sheet_title="Attestati",
    columns=[
        ("Dipendente", "dipendente"),
        ("Reparto", "reparto"),
        ("Corso", "corso"),
        ("Codice", "codice"),
        ("Completato il", "data"),
        ("Scadenza", "scadenza"),
        ("Stato", "stato"),
        ("Ente", "ente"),
        ("Numero", "numero"),
        ("Attestato", "attestato"),
    ],
    dataset=_sicurezza_attestati_rows,
    filters_label=_sicurezza_attestati_filters,
    permission=_sicurezza_attestati_permesso,
))
