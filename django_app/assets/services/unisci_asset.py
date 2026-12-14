"""Unisci due asset doppi: tutto quello che è collegato al doppione passa all'asset giusto, poi il doppione si elimina.

Usata da «Da sistemare › Possibili doppioni» (solo amministratore degli asset). Il collegato si trova da solo
(:func:`relazioni`, anche quelle nascoste: dispositivi Intune e WatchGuard, punti rete, storico, documenti, manutenzioni,
ticket, proposte dalle fonti…), così una tabella nuova collegata agli asset non va aggiunta qui a mano.

- chiave esterna: la riga passa all'asset giusto; se lì esiste già (vincolo di unicità, es. lo stesso punto rete)
  resta al doppione e se ne va con lui;
- uno-a-uno (dettagli IT, scheda macchina, QR…): passa se l'asset giusto non ce l'ha; se ce l'ha, i campi vuoti si
  riempiono con quelli del doppione;
- molti-a-molti: si aggiungono all'asset giusto;
- campi dell'asset giusto vuoti (seriale, produttore, modello, date, reparto, assegnatario…): presi dal doppione.

Sull'asset giusto resta una nota «Unito da #… il …» con i dati principali del doppione; l'audit lo scrive la vista.
Tutto in una transazione: se qualcosa non si può spostare (vincolo PROTECT) non cambia niente.
"""
from __future__ import annotations

from django.db import IntegrityError, models, transaction
from django.utils import timezone

#: Campi dell'asset copiati dal doppione quando sull'asset giusto sono vuoti.
CAMPI_DA_COMPLETARE = ("manufacturer", "model", "serial_number", "internal_number", "acronimo", "reparto",
                       "purchase_date", "production_date", "warranty_end", "asset_category_id",
                       "assigned_legacy_user_id", "assignment_to", "assignment_reparto", "assignment_location")


def _vuoto(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def anteprima(doppione, giusto) -> list[tuple[str, int]]:
    """``(cosa, quante righe)`` che passerebbero all'asset giusto (per il testo di conferma)."""
    out = []
    for rel in relazioni():
        if rel.many_to_many:
            continue
        n = rel.related_model._base_manager.filter(**{rel.field.name: doppione}).count()
        if n:
            out.append((str(rel.related_model._meta.verbose_name_plural), n))
    return out


def relazioni() -> list:
    """Tutte le tabelle che puntano a un asset, anche quelle senza nome inverso (``related_name="+"``, es. l'asset
    proposto di un indirizzo IP, l'asset nuovo di una sostituzione PC), che ``_meta.related_objects`` non elenca."""
    from assets.models import Asset

    return [f for f in Asset._meta.get_fields(include_hidden=True)
            if f.is_relation and f.auto_created and not f.concrete and not f.related_model._meta.auto_created]


def _sposta_riga(qs, campo: str, giusto) -> bool:
    try:
        with transaction.atomic():
            qs.update(**{campo: giusto})
        return True
    except IntegrityError:
        return False


def _gia_sul_giusto(modello, campo: str, righe, giusto) -> list:
    """Righe del doppione che l'asset giusto ha già (stessi valori dei vincoli di unicità che includono l'asset,
    con i vuoti considerati uguali: SQLite e SQL Server li trattano in modo diverso). Restano al doppione."""
    gruppi = [list(c.fields) for c in modello._meta.constraints
              if isinstance(c, models.UniqueConstraint) and campo in c.fields and c.condition is None]
    gruppi += [list(u) for u in modello._meta.unique_together if campo in u]
    if not gruppi:
        return []
    out = []
    for riga in righe:
        for campi in gruppi:
            filtro = {campo: giusto}
            for c in campi:
                if c == campo:
                    continue
                v = getattr(riga, modello._meta.get_field(c).attname)
                filtro[f"{c}__isnull" if v is None else c] = True if v is None else v
            if modello._base_manager.filter(**filtro).exists():
                out.append(riga.pk)
                break
    return out


def _completa(dest, sorgente, salta: str) -> list[str]:
    """Riempie i campi vuoti di ``dest`` con quelli di ``sorgente`` (stesso modello, ``salta`` = il collegamento
    all'asset). Ritorna i campi scritti."""
    scritti = []
    for f in dest._meta.concrete_fields:
        if f.primary_key or f.unique or f.name == salta:
            continue
        if f.auto_created or getattr(f, "auto_now", False) or getattr(f, "auto_now_add", False):
            continue
        if _vuoto(getattr(dest, f.attname)) and not _vuoto(getattr(sorgente, f.attname)):
            setattr(dest, f.attname, getattr(sorgente, f.attname))
            scritti.append(f.attname)
    if scritti:
        dest.save(update_fields=scritti)
    return scritti


def unisci(doppione, giusto, *, utente=None) -> dict:
    """Sposta tutto dal doppione all'asset giusto ed elimina il doppione. ValueError se non si può."""
    from assets.models import Asset

    if doppione.pk == giusto.pk:
        raise ValueError("Scegli due asset diversi.")
    esito = {"spostati": {}, "completati": [], "rimasti": {}}
    with transaction.atomic():
        doppione = Asset.objects.select_for_update().get(pk=doppione.pk)
        giusto = Asset.objects.select_for_update().get(pk=giusto.pk)
        for rel in relazioni():
            modello, campo = rel.related_model, rel.field.name
            nome = str(modello._meta.verbose_name_plural)
            if rel.many_to_many:
                if rel.through is None or rel.through._meta.auto_created:
                    gestore = rel.get_accessor_name()
                    altri = list(getattr(doppione, gestore).all())
                    if altri:
                        getattr(giusto, gestore).add(*altri)
                        esito["spostati"][nome] = len(altri)
                continue
            righe = modello._base_manager.filter(**{campo: doppione})
            if rel.one_to_one:
                riga = righe.first()
                if riga is None:
                    continue
                gia = modello._base_manager.filter(**{campo: giusto}).first()
                if gia is None:
                    righe.update(**{campo: giusto})
                    esito["spostati"][nome] = 1
                elif rel.on_delete is models.PROTECT:
                    raise ValueError(f"Entrambi gli asset hanno «{modello._meta.verbose_name}»: sistemala prima a mano.")
                else:
                    esito["completati"] += [f"{nome}.{c}" for c in _completa(gia, riga, campo)]
                continue
            n = righe.count()
            if not n:
                continue
            gia = _gia_sul_giusto(modello, campo, righe, giusto)
            if gia:
                righe = righe.exclude(pk__in=gia)
                esito["rimasti"][nome] = len(gia)
                n -= len(gia)
                if not n:
                    continue
            if _sposta_riga(righe, campo, giusto):
                esito["spostati"][nome] = n
                continue
            # Qualche riga c'è già sull'asset giusto (vincolo di unicità): si spostano le altre una per una.
            spostate = sum(_sposta_riga(modello._base_manager.filter(pk=pk), campo, giusto)
                           for pk in list(righe.values_list("pk", flat=True)))
            if spostate:
                esito["spostati"][nome] = spostate
            if n - spostate:
                if rel.on_delete is models.PROTECT:
                    raise ValueError(f"«{nome}»: {n - spostate} righe non si possono spostare.")
                esito["rimasti"][nome] = n - spostate
        for f in Asset._meta.many_to_many:
            altri = list(getattr(doppione, f.name).all())
            if altri:
                getattr(giusto, f.name).add(*altri)
        campi = []
        for c in CAMPI_DA_COMPLETARE:
            if _vuoto(getattr(giusto, c)) and not _vuoto(getattr(doppione, c)):
                if c == "acronimo" and Asset.objects.filter(acronimo=doppione.acronimo).exclude(pk=doppione.pk).exists():
                    continue
                setattr(giusto, c, getattr(doppione, c))
                campi.append(c)
        esito["completati"] += campi
        dati = " · ".join(x for x in (doppione.name, doppione.get_asset_type_display(), doppione.serial_number or "",
                                      doppione.model or "") if x)
        nota = f"Unito da #{doppione.asset_tag} il {timezone.localdate():%d/%m/%Y}" \
               f"{' da ' + utente.username if getattr(utente, 'username', '') else ''}: {dati}."
        giusto.notes = f"{giusto.notes.rstrip()}\n{nota}".strip()
        giusto.save(update_fields=[*campi, "notes", "updated_at"])
        esito["doppione"] = {"id": doppione.pk, "asset_tag": doppione.asset_tag, "name": doppione.name}
        doppione.delete()
    return esito
