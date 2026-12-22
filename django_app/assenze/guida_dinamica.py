"""Guida dinamica delle Assenze: «Riepilogo», «Le mie richieste» e «Assenze del reparto».

Privacy: di chi chiede solo conteggi per stato e date delle proprie richieste; di chi approva solo IL NUMERO
di richieste in attesa. Mai nomi, tipi di assenza altrui, motivazioni, note o certificati.
Le righe vengono dalle stesse funzioni delle viste (``_load_personal``, ``mie_richieste.contesto``,
``count_pending_for_manager``).
"""
from __future__ import annotations

from django.urls import reverse

from core.guida_dinamica import Comando, Pagina, Passo, Spiegazione

MODULO = "Assenze"
LIMITE_ELENCO = 40      # come ``limite_elenco`` di «Le mie richieste»
CHI_APPROVA = "chi ha il permesso di approvare le assenze (capo reparto o amministrazione)"


def _permessi(request) -> dict:
    from .views import _helpers

    return _helpers._assenze_permissions(request)


def _vede_reparto(request) -> bool:
    return _permessi(request).get("view_scope") in {"all", "reparto"}


def _decide(request) -> bool:
    return bool(_permessi(request).get("can_edit_events"))


def _vede_calendario(request) -> bool:
    return bool(_permessi(request).get("can_view_calendar"))


def _admin(request) -> bool:
    from .views import _helpers

    return bool(_helpers.user_can_modulo_action(request, "assenze", "admin_assenze"))


def _in_coda(request) -> int:
    """Richieste che aspettano la decisione di chi guarda: solo il numero."""
    from .views import _helpers

    if not _vede_reparto(request):
        return 0
    nome, email, legacy_id = _helpers._legacy_identity(request)
    return _helpers.count_pending_for_manager(legacy_id, manager_name=nome, manager_email=email)


def _gruppi_personali(request) -> list[dict]:
    """Le proprie richieste nei gruppi della pagina (In attesa, In programma, Passate, Rifiutate)."""
    from . import mie_richieste, solleciti
    from .views import _helpers

    nome, email, _legacy_id = _helpers._legacy_identity(request)
    righe = _helpers._load_personal(nome, email, limit=LIMITE_ELENCO, prima_aperte=True)
    solleciti.annota_richieste_personali(righe)
    return mie_richieste.contesto(righe)["mr_gruppi"]


def _da_sollecitare(gruppi: list[dict]) -> list[dict]:
    """In attesa da almeno i giorni del sollecito, con «Sollecita» premibile adesso."""
    from .hr import impostazioni

    dopo = int(impostazioni().sollecito_dopo_giorni or 0)
    attesa = next((g["righe"] for g in gruppi if g["chiave"] == "attesa"), [])
    return [
        r for r in attesa
        if r.get("sollecito_visibile") and not r.get("sollecito_prossimo") and r.get("_attesa_giorni", -1) >= dopo
    ]


def _passo_approva(n: int, *, in_pagina: bool) -> Passo:
    return Passo(
        testo=f"{n} richiest{'a aspetta' if n == 1 else 'e aspettano'} la tua decisione.",
        aiuto="Per ogni riga «Approva» oppure «Rifiuta» (con il motivo): chi ha chiesto riceve l'esito.",
        livello="warn", pulsante="Approva",
        azione="ancora" if in_pagina else "url",
        bersaglio="in-attesa" if in_pagina else reverse("assenze_car_dashboard") + "#in-attesa",
    )


def _spiegazioni() -> list[Spiegazione]:
    from . import mie_richieste
    from .constants import PERMESSO_MIN_MINUTES
    from .hr import impostazioni
    from .views import _helpers
    from .views.richieste import RIPETI_MAX_GIORNI

    imp = impostazioni()
    stati = _helpers._MOD_TO_CONSENSO
    titoli = {chiave: titolo for chiave, titolo, _compatta, _aperta in mie_richieste.GRUPPI}
    automatico = (
        f"; al capo parte da solo dopo {imp.sollecito_dopo_giorni} giorni in attesa" if imp.sollecito_attivo
        else "; i solleciti sono spenti in Impostazioni"
    )
    return [
        Spiegazione(stati["2"], "Richiesta inviata: il capo non ha ancora deciso. Finché è in attesa puoi "
                    "modificarla o eliminarla."),
        Spiegazione(stati["0"], "Il capo (o l'amministrazione) ha detto sì: l'assenza è confermata."),
        Spiegazione(stati["1"], "Il capo ha detto no: accanto alla richiesta trovi la nota con il motivo, se "
                    "l'ha scritta."),
        Spiegazione(titoli["programma"], "Richieste approvate che devono ancora finire: le prossime assenze."),
        Spiegazione(titoli["passate"], "Richieste approvate già finite."),
        Spiegazione("Sollecita", "Manda al capo una mail per ricordargli di decidere. Dopo averlo premuto il "
                    "pulsante diventa «Sollecitata» finché non si può sollecitare di nuovo.",
                    f"di nuovo dopo {max(1, int(imp.sollecito_ripeti_giorni or 1))} giorni{automatico}"),
        Spiegazione("Reparto: da decidere", "Le richieste dei tuoi dipendenti che aspettano la tua decisione. "
                    "Quelle rimaste in attesa e finite da troppo tempo escono dalla coda e restano nello storico.",
                    f"fuori dalla coda dopo {_helpers.CODA_GIORNI_DOPO_FINE} giorni dalla fine"),
        Spiegazione("Permesso", "Assenza a ore nello stesso giorno. Si può ripetere su più giorni con una sola "
                    "richiesta.", f"almeno {PERMESSO_MIN_MINUTES} minuti; ripetibile per al massimo "
                    f"{RIPETI_MAX_GIORNI} giorni di calendario"),
        Spiegazione("Gestita su SharePoint", "Richiesta nata nell'app SharePoint: si modifica, si elimina "
                    "e si approva da lì, non dal portale."),
    ]


class PaginaMieRichieste(Pagina):
    rotte = ("assenze_gestione",)
    modulo = MODULO
    titolo = "Le mie richieste"
    in_pagina = True        # le ancore dei passi sono in questa pagina

    def stato(self, request, kwargs):
        gruppi = _gruppi_personali(request)
        righe = []
        if not gruppi:
            righe.append("Non hai ancora inserito richieste.")
        for g in gruppi:
            nota = f" ({g['nota']})" if g["nota"] else ""
            righe.append(f"Le tue richieste · {g['titolo']}: {len(g['righe'])}{nota}.")
        if _vede_reparto(request):
            righe.append(f"Richieste del reparto che aspettano la tua decisione: {_in_coda(request)}.")
        return righe

    def passi(self, request, kwargs):
        passi = []
        n = _in_coda(request) if _decide(request) else 0
        if n:
            passi.append(_passo_approva(n, in_pagina=False))
        ferme = _da_sollecitare(_gruppi_personali(request))
        if ferme:
            piu_vecchia = max(ferme, key=lambda r: r["_attesa_giorni"])["attesa_label"]
            passi.append(Passo(
                testo=f"{len(ferme)} tu{'a richiesta è' if len(ferme) == 1 else 'e richieste sono'} ancora in "
                      f"attesa ({piu_vecchia}).",
                aiuto="«Sollecita» sulla riga manda al capo una mail per ricordargli di decidere.",
                livello="info", pulsante="Sollecita",
                azione="ancora" if self.in_pagina else "url",
                bersaglio="mr-attesa" if self.in_pagina else reverse("assenze_gestione") + "#mr-attesa",
            ))
        return passi

    def spiegazioni(self, request, kwargs):
        return _spiegazioni()


class PaginaMenuAssenze(PaginaMieRichieste):
    rotte = ("assenze_menu",)
    titolo = "Riepilogo"
    in_pagina = False


class PaginaAssenzeReparto(Pagina):
    rotte = ("assenze_car_dashboard",)
    modulo = MODULO
    titolo = "Assenze del reparto"

    def puo_vedere(self, request, kwargs):
        # La vista rifiuta solo chi vede le sole proprie richieste.
        return _permessi(request).get("view_scope") != "own"

    def _azienda(self, request) -> int:
        from .views.richieste import count_all_pending

        return count_all_pending() if _permessi(request).get("view_scope") == "all" else 0

    def stato(self, request, kwargs):
        righe = [f"Richieste che aspettano la tua decisione: {_in_coda(request)}."]
        if _permessi(request).get("view_scope") == "all":
            righe.append(f"In attesa in tutta l'azienda: {self._azienda(request)}.")
        if not _decide(request):
            righe.append("Sola consultazione: non puoi approvare né rifiutare.")
        return righe

    def passi(self, request, kwargs):
        passi = []
        perms = _permessi(request)
        n = _in_coda(request) if _decide(request) else 0
        if n:
            passi.append(_passo_approva(n, in_pagina=True))
        azienda = self._azienda(request) if perms.get("can_update_any") else 0
        if azienda > n:
            passi.append(Passo(
                testo=f"In tutta l'azienda {azienda} richiest{'a è' if azienda == 1 else 'e sono'} in attesa.",
                aiuto="La scheda «Tutta l'azienda» mostra la coda di tutto il personale.",
                livello="info", pulsante="Tutta l'azienda", azione="url",
                bersaglio=reverse("assenze_car_dashboard") + "?scope=all#in-attesa",
            ))
        return passi

    def spiegazioni(self, request, kwargs):
        return _spiegazioni()


def _tabella_di_prova() -> None:
    """Nei DB SQLite di test e anteprima la tabella legacy ``assenze`` non esiste: la crea (nella transazione)."""
    from django.db import connection

    from core.legacy_utils import legacy_table_columns

    if connection.vendor != "sqlite" or legacy_table_columns("assenze"):
        return
    with connection.cursor() as c:
        c.execute(
            "CREATE TABLE IF NOT EXISTS assenze (id INTEGER PRIMARY KEY, utente_id INTEGER, capo_reparto_id INTEGER, "
            "email_esterna TEXT, copia_nome TEXT, tipo_assenza TEXT, data_inizio DATETIME, data_fine DATETIME, "
            "consenso TEXT, moderation_status INTEGER, motivazione_richiesta TEXT, created_datetime DATETIME, "
            "modified_datetime DATETIME)"
        )
    legacy_table_columns.cache_clear()


def _scenario_richiesta_ferma(request) -> dict:
    """Una richiesta di chi guarda in attesa da cinque giorni, con i solleciti accesi."""
    from datetime import timedelta

    from django.utils import timezone

    from .hr import impostazioni
    from .views import _helpers
    from .views.richieste import _insert_assenza

    _tabella_di_prova()
    imp = impostazioni()
    imp.sollecito_attivo, imp.sollecito_dopo_giorni = True, 2
    imp.save()
    nome, email, _legacy_id = _helpers._legacy_identity(request)
    inizio = timezone.localtime().replace(hour=8, minute=0, second=0, microsecond=0, tzinfo=None) + timedelta(days=10)
    # Riga di prova: niente automazioni (il flag va sempre spento, la connessione è riusata).
    _helpers._set_automation_queue_skip(True)
    try:
        _insert_assenza({
            "copia_nome": nome,
            "email_esterna": email or "guida.eval@example.com",
            "tipo_assenza": "Ferie",
            "data_inizio": inizio,
            "data_fine": inizio + timedelta(hours=9),
            "motivazione_richiesta": "Prova",
            "consenso": "In attesa",
            "moderation_status": 2,
            "created_datetime": timezone.now() - timedelta(days=5),
            "modified_datetime": timezone.now(),
        })
    finally:
        _helpers._set_automation_queue_skip(False)
    return {}


# Scenari sintetici per ``ai_eval --guida``: righe di prova dentro una transazione che viene annullata.
SCENARI = {"richiesta_ferma": _scenario_richiesta_ferma}

PAGINE = [PaginaMieRichieste(), PaginaMenuAssenze(), PaginaAssenzeReparto()]

COMANDI = [
    Comando("ferie permesso permessi malattia assenza assenze richiedere richiesta chiedere chiedo nuova giorno "
            "giorni flessibilita", "Nuova richiesta", "Assenze › Nuova richiesta", "assenze_richiesta"),
    Comando("modificare modifico cambiare cambio correggere richiesta ferie permesso assenza date", "Modifica",
            "Assenze › Le mie richieste › In attesa", "assenze_gestione", query="#mr-attesa"),
    Comando("eliminare elimino cancellare cancello annullare annullo togliere richiesta ferie permesso assenza",
            "Elimina", "Assenze › Le mie richieste", "assenze_gestione"),
    Comando("sollecitare sollecito sollecita ricordare capo risposta richiesta ferma attesa", "Sollecita",
            "Assenze › Le mie richieste › In attesa", "assenze_gestione", query="#mr-attesa"),
    Comando("approvare approvo rifiutare rifiuto decidere richieste ferie permessi dipendenti reparto", "Approva",
            "Assenze › Assenze del reparto › Richieste in attesa", "assenze_car_dashboard", query="#in-attesa",
            permesso=_decide, chi=CHI_APPROVA),
    Comando("calendario assenze assenti assente colleghi reparto vedere chi manca", "Calendario",
            "Assenze › Calendario", "assenze_calendario", permesso=_vede_calendario),
    Comando("certificare certifico certifica certificazione presenza timbratura mancata dimenticata",
            "Salva certificazione", "Assenze › Certifica presenza", "assenze_certifica_presenza", permesso=_admin,
            chi="l'amministrazione (permesso di gestione delle Assenze)"),
    Comando("esportare esporto scaricare scarico csv excel elenco richieste assenze", "Esporta CSV",
            "Assenze › Le mie richieste", "assenze_gestione"),
]
