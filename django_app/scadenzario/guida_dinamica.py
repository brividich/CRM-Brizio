"""Guida dinamica dello Scadenzario: «Scadenze generiche», scheda dell'attività, «Avvisi» e «Gestione scadenzario».

Conteggi con le stesse regole delle viste (``_qs_visibili``, ``categorie_visibili``, ``categorie_gestibili``,
``puo_vedere_scadenza``, ``puo_gestire_pannello``, ``avvisi.anteprima``, ``controlli.da_sistemare``): mai titoli,
descrizioni, ubicazioni, indirizzi email o nomi di persone. Dell'attività si dicono solo numero e categoria.
"""
from __future__ import annotations

from django.urls import reverse
from django.utils import timezone

from core.guida_dinamica import Comando, Pagina, Passo, Spiegazione

MODULO = "Scadenzario"
CHI_PANNELLO = "chi gestisce lo scadenzario (Scadenzario › Gestione › «Chi gestisce questo pannello»)"
CHI_CATEGORIA = ("chi gestisce lo scadenzario, che può darti «Vede e gestisce» sulla categoria "
                 "(Scadenzario › Categorie)")


# ── Permessi: le stesse funzioni delle viste ────────────────────────────────

def _usa_modulo(request) -> bool:
    from .permessi import puo_usare_modulo

    return bool(puo_usare_modulo(request))


def _gestisce_categorie(request) -> bool:
    """Come ``scadenza_nuova`` e ``scadenze_massa``: gestisce tutto (None) o almeno una categoria."""
    from .permessi import categorie_gestibili

    gestibili = categorie_gestibili(request)
    return gestibili is None or bool(gestibili)


def _pannello(request) -> bool:
    from .permessi import puo_gestire_pannello

    return bool(puo_gestire_pannello(request))


def _vede_avvisi(request) -> bool:
    from .permessi import categorie_visibili

    visibili = categorie_visibili(request, solo_intere=True)
    return visibili is None or bool(visibili)


# ── Soglie lette dal codice ─────────────────────────────────────────────────

def _soglia_vicina() -> int:
    """Ultimo giorno con l'etichetta arancione «tra N gg» (filtro ``stato_giorni``, lo stesso di «entro 30 giorni»)."""
    from .templatetags.scadenzario_tags import stato_giorni

    return max((g for g in range(0, 366) if stato_giorni(g)[0] == "sz-vicina"), default=0)


def _ora(coppia) -> str:
    return "{:02d}:{:02d}".format(*coppia)


def _plurale(n: int, uno: str, molti: str) -> str:
    return f"{n} {uno if n == 1 else molti}"


def _spiegazioni_stati() -> list[Spiegazione]:
    soglia = _soglia_vicina()
    return [
        Spiegazione("scaduta", "La data di scadenza è passata e non è ancora stato registrato il rinnovo: etichetta "
                    "rossa «scaduta da N gg»."),
        Spiegazione("In scadenza", "Mancano pochi giorni alla scadenza: etichetta arancione «tra N gg» (o «oggi»). "
                    "Oltre la soglia l'etichetta è verde.", f"fino a {soglia} giorni"),
        Spiegazione("senza data", "L'attività non ha ancora una scadenza: manca la data, oppure l'ultimo controllo "
                    "o la validità in mesi per calcolarla."),
        Spiegazione("sospesa", "Attività messa da parte: non compare nell'elenco (salvo «anche le sospese») e non "
                    "manda avvisi."),
        Spiegazione("unita al modulo", "L'attività è una voce unica con quella del modulo collegato: la data arriva da "
                    "lì e il rinnovo si registra lì, oppure si separa l'attività."),
        Spiegazione("solo riepilogo", "L'attività non ha indirizzi propri: niente avviso singolo, compare solo nel "
                    "riepilogo mensile della categoria."),
        Spiegazione("✓ Rinnovato oggi", "Registra il controllo con la data di oggi e calcola la prossima scadenza "
                    "dalla validità. Compare solo a chi gestisce la categoria e solo se l'attività ha la validità "
                    "in mesi e non è unita a un modulo."),
    ]


def _spiegazioni_avvisi() -> list[Spiegazione]:
    from . import avvisi as av

    conf = av.impostazioni()
    return [
        Spiegazione("Preavviso", "Quanti giorni prima della scadenza parte l'avviso alle email dell'attività. "
                    "L'attività o la categoria possono averne uno proprio.", f"{conf['preavviso']} giorni (generale)"),
        Spiegazione("Ripeti ogni", "Ogni quanti giorni l'avviso si ripete finché il rinnovo non viene registrato.",
                    f"{conf['ripeti']} giorni (generale)"),
        Spiegazione("Riepilogo mensile", "Il 1° del mese, alle email della categoria, l'elenco delle attività scadute "
                    "o in scadenza nella finestra.",
                    f"prossimi {conf['riepilogo']} giorni, alle {_ora(av.ORA_RIEPILOGO)}"),
        Spiegazione("Prossimo invio", "Gli avvisi delle attività partono una volta al giorno.",
                    f"ogni giorno alle {_ora(av.ORA_AVVISI)}"),
        Spiegazione("Avvisa anche dopo la scadenza", "Impostazione della categoria: se è spenta, un'attività scaduta "
                    "e non rinnovata smette di mandare avvisi."),
    ]


# ── Pagine ──────────────────────────────────────────────────────────────────

class PaginaElenco(Pagina):
    rotte = ("scadenzario:elenco",)
    modulo = MODULO
    titolo = "Scadenze generiche"

    def puo_vedere(self, request, kwargs):
        return _usa_modulo(request)

    def _dati(self, request) -> dict:
        from . import views
        from .permessi import categorie_gestibili

        oggi = timezone.localdate()
        soglia = _soglia_vicina()
        gestibili = categorie_gestibili(request)
        # Stesso perimetro della vista: visibili, senza le sospese (i contatori in alto).
        visibili = views._qs_visibili(request)
        attive = list(visibili.filter(is_active=True))
        con_data = [(s, s.giorni_alla_scadenza(oggi)) for s in attive if s.data_scadenza]
        scadute = [s for s, g in con_data if g < 0]

        def gestibile(s):
            return gestibili is None or s.categoria_id in gestibili

        return {
            "tutte": len(attive),
            "scadute": len(scadute),
            "vicine": sum(1 for _s, g in con_data if 0 <= g <= soglia),
            "senza_data": sum(1 for s in attive if not s.data_scadenza),
            "sospese": visibili.filter(is_active=False).count(),
            "senza_responsabile": sum(1 for s in attive if not s.responsabile_id),
            "senza_destinatari": sum(1 for s in attive if not s.destinatari),
            "rinnovabili": sum(1 for s in scadute if gestibile(s) and s.validita_mesi and not s.unita),
            "massa": gestibili is None or bool(gestibili),
            "soglia": soglia,
        }

    def stato(self, request, kwargs):
        d = self._dati(request)
        if not (d["tutte"] or d["sospese"]):
            return ["Non ci sono attività che puoi vedere."]
        righe = [
            f"Attività attive che vedi: {d['tutte']} (scadute: {d['scadute']}, entro {d['soglia']} giorni: "
            f"{d['vicine']}, senza data: {d['senza_data']}).",
        ]
        if d["sospese"]:
            righe.append(f"Sospese: {d['sospese']}.")
        righe.append(f"Senza responsabile: {d['senza_responsabile']}. Senza destinatari degli avvisi: "
                     f"{d['senza_destinatari']}.")
        righe.append("Puoi inserire e modificare attività." if d["massa"] else "Su queste attività hai la sola lettura.")
        return righe

    def passi(self, request, kwargs):
        d = self._dati(request)
        base = reverse("scadenzario:elenco")
        passi = []
        if d["scadute"]:
            if d["rinnovabili"]:
                passi.append(Passo(
                    testo=f"{_plurale(d['scadute'], 'attività è scaduta', 'attività sono scadute')}.",
                    aiuto="Se il controllo è stato fatto oggi premi «✓ Rinnovato oggi» sulla riga; per un'altra data, "
                          "note o un allegato apri l'attività. Se non serve più selezionala e scegli «Sospendi».",
                    livello="danger", pulsante="✓ Rinnovato oggi", azione="url", bersaglio=f"{base}?stato=scadute",
                ))
            else:
                passi.append(Passo(
                    testo=f"{_plurale(d['scadute'], 'attività è scaduta', 'attività sono scadute')}.",
                    aiuto="Il rinnovo lo registra chi gestisce la categoria: avvisalo, oppure apri l'attività per "
                          "vedere chi è il responsabile.",
                    livello="danger", pulsante="scadute", azione="url", bersaglio=f"{base}?stato=scadute",
                ))
        if d["vicine"]:
            passi.append(Passo(
                testo=f"{_plurale(d['vicine'], 'attività scade', 'attività scadono')} entro {d['soglia']} giorni.",
                aiuto="Organizza il controllo prima della scadenza; fatto il controllo registra il rinnovo.",
                livello="warn", pulsante=f"entro {d['soglia']} giorni", azione="url", bersaglio=f"{base}?stato=30",
            ))
        if d["massa"] and d["senza_responsabile"]:
            passi.append(Passo(
                testo=f"{_plurale(d['senza_responsabile'], 'attività non ha', 'attività non hanno')} un responsabile.",
                aiuto="Seleziona le righe, scegli «Assegna il responsabile» in «Cosa fare» e premi «Applica».",
                livello="info", pulsante="Assegna il responsabile", azione="url",
                bersaglio=f"{base}?senza=responsabile",
            ))
        if d["massa"] and d["senza_destinatari"]:
            passi.append(Passo(
                testo=f"{_plurale(d['senza_destinatari'], 'attività non manda', 'attività non mandano')} "
                      "l'avviso singolo: manca chi lo riceve.",
                aiuto="Seleziona le righe e scegli «Aggiungi destinatari degli avvisi» oppure «Usa i destinatari "
                      "della categoria», poi «Applica».",
                livello="info", pulsante="Aggiungi destinatari degli avvisi", azione="url",
                bersaglio=f"{base}?senza=destinatari",
            ))
        return passi

    def spiegazioni(self, request, kwargs):
        return [*_spiegazioni_stati(), *_spiegazioni_avvisi()]


class PaginaAttivita(Pagina):
    rotte = ("scadenzario:scadenza_dettaglio",)
    modulo = MODULO
    titolo = "Scheda dell'attività"

    def _scadenza(self, request, kwargs):
        from .models import ScadenzaGenerica
        from .permessi import puo_vedere_scadenza

        pk = kwargs.get("pk")
        if not pk:
            return None
        s = ScadenzaGenerica.objects.select_related("categoria").filter(pk=pk).first()
        if s is None or not puo_vedere_scadenza(request, s):
            return None
        return s

    def puo_vedere(self, request, kwargs):
        return self._scadenza(request, kwargs) is not None

    def stato(self, request, kwargs):
        from . import collegamenti
        from .permessi import puo_gestire_categoria
        from .templatetags.scadenzario_tags import stato_giorni

        s = self._scadenza(request, kwargs)
        if s is None:
            return []
        righe = [f"Attività n. {s.pk}, categoria «{s.categoria.nome}»: {stato_giorni(s.giorni_alla_scadenza())[1]}"
                 f"{' (sospesa)' if not s.is_active else ''}{' (unita al modulo)' if s.unita else ''}."]
        righe.append(f"Validità: {f'{s.validita_mesi} mesi' if s.validita_mesi else 'non indicata'}. "
                     f"Responsabile: {'assegnato' if s.responsabile_id else 'nessuno'}. "
                     f"Destinatari degli avvisi: {len(s.destinatari) or 'nessuno (solo riepilogo)'}.")
        righe.append(f"Rinnovi registrati: {s.rinnovi.count()}. Collegamenti: {len(collegamenti.collegamenti_di(s))}.")
        righe.append("Puoi rinnovarla e modificarla." if puo_gestire_categoria(request, s.categoria_id)
                     else "Su questa attività hai la sola lettura.")
        return righe

    def passi(self, request, kwargs):
        from .permessi import puo_gestire_categoria

        s = self._scadenza(request, kwargs)
        if s is None or not puo_gestire_categoria(request, s.categoria_id) or not s.is_active:
            return []
        modifica = reverse("scadenzario:scadenza_modifica", args=[s.pk])
        passi = []
        giorni = s.giorni_alla_scadenza()
        if s.unita:
            if giorni is not None and giorni < 0:
                passi.append(Passo(
                    testo="L'attività è scaduta, ma la data arriva dal modulo collegato.",
                    aiuto="Aggiorna la scadenza nel modulo collegato (link in «Collegamenti»); per tenerla qui con "
                          "una data propria premi «Separa».",
                    livello="danger", pulsante="Separa", azione="ancora", bersaglio="collegamenti",
                ))
        elif giorni is not None and giorni <= _soglia_vicina():
            scaduta = giorni < 0
            if s.validita_mesi:
                passi.append(Passo(
                    testo="L'attività è scaduta." if scaduta else f"L'attività scade tra {giorni} giorni.",
                    aiuto=f"Fatto il controllo oggi premi «✓ Rinnovato oggi»: la prossima scadenza è oggi + "
                          f"{s.validita_mesi} mesi. Per un'altra data, note o un allegato usa «Rinnovo con altra "
                          "data, note o allegato».",
                    livello="danger" if scaduta else "warn", pulsante="✓ Rinnovato oggi",
                    azione="ancora", bersaglio="sz-rinnova",
                ))
            else:
                passi.append(Passo(
                    testo="L'attività è scaduta." if scaduta else f"L'attività scade tra {giorni} giorni.",
                    aiuto="Senza validità in mesi il rinnovo si registra a mano: apri «Registra controllo / rinnovo», "
                          "metti la data e la nuova scadenza e premi «Registra».",
                    livello="danger" if scaduta else "warn", pulsante="Registra",
                    azione="ancora", bersaglio="sz-registra",
                ))
        elif giorni is None:
            passi.append(Passo(
                testo="L'attività non ha una scadenza.",
                aiuto="In «Modifica» metti la data di scadenza, oppure l'ultimo controllo e la validità in mesi.",
                livello="warn", pulsante="Modifica", azione="url", bersaglio=modifica,
            ))
        mancano = [nome for nome, manca in (("il responsabile", not s.responsabile_id),
                                            ("chi riceve gli avvisi", not s.destinatari)) if manca]
        if mancano:
            passi.append(Passo(
                testo=f"Manca {' e '.join(mancano)}.",
                aiuto="In «Modifica» scegli il «Responsabile» e scrivi gli indirizzi degli avvisi (o usa quelli "
                      "della categoria).",
                livello="info", pulsante="Modifica", azione="url", bersaglio=modifica,
            ))
        return passi

    def spiegazioni(self, request, kwargs):
        from . import avvisi as av

        voci = [*_spiegazioni_stati()]
        s = self._scadenza(request, kwargs)
        if s is not None:
            conf = av.impostazioni()
            voci.append(Spiegazione(
                "Avvisi di questa attività", "Preavviso e ripetizione valgono nell'ordine: quelli dell'attività, poi "
                "quelli della categoria, poi l'impostazione generale.",
                f"preavviso {s.preavviso_effettivo(conf['preavviso'])} giorni, ripetizione ogni "
                f"{s.ripeti_effettivo(conf['ripeti'])} giorni, dopo la scadenza "
                f"{'continua' if s.categoria.avvisa_dopo_scadenza else 'si ferma'}",
            ))
        voci.append(Spiegazione("Collega e Unisci", "«Collega» fa rimandare l'una all'altra due schede che tengono "
                                "ciascuna la sua data; «Unisci» ne fa una voce sola che prende la data dal modulo."))
        return voci


class PaginaAvvisi(Pagina):
    rotte = ("scadenzario:avvisi",)
    modulo = MODULO
    titolo = "Avvisi"

    def puo_vedere(self, request, kwargs):
        return _vede_avvisi(request)

    def _dati(self, request) -> dict:
        from django.db.models import Q

        from . import avvisi as av
        from .models import AvvisoInviato
        from .permessi import categorie_visibili

        visibili = categorie_visibili(request, solo_intere=True)
        anteprima = av.anteprima(categorie=visibili)
        qs = AvvisoInviato.objects.all()
        if visibili is not None:
            qs = qs.filter(Q(categoria_id__in=visibili) | Q(scadenza__categoria_id__in=visibili))
        ultimi = list(qs.values_list("riuscito", flat=True)[:300])     # come «Già inviati (ultimi 300)»
        return {
            "giorno": anteprima["giorno"],
            "partono": len(anteprima["partono"]),
            "senza": len(anteprima["senza"]),
            "senza_categoria": sum(1 for r in anteprima["senza"] if not r["scadenza"].categoria.destinatari),
            "aspettano": len(anteprima["aspettano"]),
            "falliti": sum(1 for ok in ultimi if not ok),
            "riepilogo": av.prossimo_riepilogo(),
        }

    def stato(self, request, kwargs):
        from . import avvisi as av

        d = self._dati(request)
        righe = [
            f"Prossimo invio: {d['giorno']:%d/%m/%Y} alle {_ora(av.ORA_AVVISI)}, {_plurale(d['partono'], 'mail', 'mail')}.",
            f"Nel preavviso senza destinatari: {d['senza']} (di cui con la categoria senza destinatari: "
            f"{d['senza_categoria']}). Già avvisate, ripartono più avanti: {d['aspettano']}.",
            f"Riepilogo mensile: prossimo invio {d['riepilogo']:%d/%m/%Y} alle {_ora(av.ORA_RIEPILOGO)}.",
        ]
        if d["falliti"]:
            righe.append(f"Invii non riusciti tra gli ultimi 300: {d['falliti']}.")
        return righe

    def passi(self, request, kwargs):
        d = self._dati(request)
        passi = []
        if d["senza_categoria"] and _gestisce_categorie(request):
            passi.append(Passo(
                testo=f"{_plurale(d['senza_categoria'], 'attività in scadenza non avvisa', 'attività in scadenza non avvisano')} "
                      "nessuno: né l'attività né la sua categoria hanno destinatari.",
                aiuto="In «Categorie» premi «Apri» sulla categoria e scrivi gli indirizzi del riepilogo mensile.",
                livello="danger", pulsante="Apri", azione="url", bersaglio=reverse("scadenzario:categorie"),
            ))
        if d["senza"] and _gestisce_categorie(request):
            passi.append(Passo(
                testo=f"{_plurale(d['senza'], 'attività nel preavviso non ha', 'attività nel preavviso non hanno')} "
                      "l'avviso singolo.",
                aiuto="Nell'elenco seleziona le righe e scegli «Aggiungi destinatari degli avvisi», poi «Applica».",
                livello="warn", pulsante="Aggiungi destinatari degli avvisi", azione="url",
                bersaglio=f"{reverse('scadenzario:elenco')}?senza=destinatari",
            ))
        return passi

    def spiegazioni(self, request, kwargs):
        return [
            *_spiegazioni_avvisi(),
            Spiegazione("Nel preavviso senza destinatari", "Attività vicine alla scadenza senza indirizzi propri: "
                        "restano nel riepilogo mensile della categoria, se la categoria ha destinatari."),
            Spiegazione("Già avvisate", "Hanno già ricevuto l'avviso: il prossimo parte quando è passata la "
                        "ripetizione."),
            Spiegazione("non inviato", "Invio fallito (indirizzo o server di posta): l'esito accanto dice il motivo."),
        ]


class PaginaGestione(Pagina):
    rotte = ("scadenzario:gestione",)
    modulo = MODULO
    titolo = "Gestione scadenzario"

    def puo_vedere(self, request, kwargs):
        return _pannello(request)

    def stato(self, request, kwargs):
        from .controlli import da_sistemare
        from .models import RegolaVisibilita, VoceConfig
        from .visibilita import CHIAVE_PANNELLO

        voci = da_sistemare()
        righe = [
            f"Voci impostate: {VoceConfig.objects.count()}. Regole di visibilità: "
            f"{RegolaVisibilita.objects.exclude(chiave=CHIAVE_PANNELLO).count()}. Regole su chi gestisce il "
            f"pannello: {RegolaVisibilita.objects.filter(chiave=CHIAVE_PANNELLO).count()}.",
        ]
        if voci:
            righe.append("Da sistemare: " + "; ".join(f"{v['titolo']}: {v['n']}" for v in voci) + ".")
        else:
            righe.append("Niente da sistemare nelle scadenze generiche.")
        return righe

    def passi(self, request, kwargs):
        from .controlli import da_sistemare

        return [
            Passo(testo=f"{v['titolo']}: {v['n']}.", aiuto=v["spiegazione"], livello="danger" if v["grave"] else "warn",
                  pulsante=v["titolo"], azione="url", bersaglio=v["link"])
            for v in da_sistemare()
        ]

    def spiegazioni(self, request, kwargs):
        from .models import RegolaVisibilita as R

        livelli = dict(R.LIVELLO_CHOICES)
        ambiti = dict(R.AMBITO_CHOICES)
        return [
            Spiegazione(livelli[R.LIVELLO_VEDE], "La regola fa vedere la voce (fonte, categoria o attività) e tutto "
                        "ciò che sta sotto."),
            Spiegazione(livelli[R.LIVELLO_GESTISCE], "Oltre a vedere, inserisce, modifica e rinnova le attività della "
                        "categoria. Vale sempre per tutta la voce."),
            Spiegazione(ambiti[R.AMBITO_PROPRI], "Fa vedere solo le attività di cui la persona è responsabile; non "
                        "dà mai la gestione."),
            Spiegazione(ambiti[R.AMBITO_TEAM], "Come «Propri», più le attività delle persone del suo team."),
            Spiegazione("Chi gestisce questo pannello", "Gli amministratori del portale sempre; qui si aggiungono altri "
                        "ruoli o persone, che vedono e gestiscono tutto lo scadenzario."),
            Spiegazione("Da sistemare", "Cosa manca alle scadenze generiche: in rosso le voci per cui si perdono mail "
                        "o accessi."),
        ]


# ── Scenari sintetici per ``ai_eval --guida`` (righe di prova in una transazione annullata) ──

def _categoria_di_prova(*, destinatari: bool = True):
    from .models import CategoriaScadenza

    return CategoriaScadenza.objects.create(
        nome="Prova guida dinamica", email_avviso="guida.eval@example.com" if destinatari else "",
    )


def _attivita_di_prova(request, *, giorni: int, categoria=None, **campi):
    from datetime import timedelta

    from .models import ScadenzaGenerica

    oggi = timezone.localdate()
    dati = {
        "categoria": categoria or _categoria_di_prova(), "titolo": "Prova guida dinamica",
        "validita_mesi": 12, "data_scadenza": oggi + timedelta(days=giorni),
        "email_avviso": "guida.eval@example.com", "responsabile": request.user,
    }
    dati.update(campi)
    return ScadenzaGenerica.objects.create(**dati)


def _scenario_elenco_scaduta(request) -> dict:
    """Un'attività con validità in mesi scaduta da 5 giorni: si registra il rinnovo dall'elenco."""
    _attivita_di_prova(request, giorni=-5)
    return {}


def _scenario_attivita_scaduta(request) -> dict:
    """La scheda di un'attività scaduta con validità in mesi: «✓ Rinnovato oggi»."""
    return {"pk": _attivita_di_prova(request, giorni=-3).pk}


def _scenario_attivita_in_regola(request) -> dict:
    """La scheda di un'attività lontana dalla scadenza, con responsabile e destinatari: niente da fare."""
    return {"pk": _attivita_di_prova(request, giorni=200).pk}


def _scenario_categoria_senza_destinatari(request) -> dict:
    """Una categoria con attività ma senza destinatari del riepilogo: la prima voce di «Da sistemare»."""
    _attivita_di_prova(request, giorni=200, categoria=_categoria_di_prova(destinatari=False))
    return {}


SCENARI = {
    "elenco_scaduta": _scenario_elenco_scaduta,
    "attivita_scaduta": _scenario_attivita_scaduta,
    "attivita_in_regola": _scenario_attivita_in_regola,
    "categoria_senza_destinatari": _scenario_categoria_senza_destinatari,
}

PAGINE = [PaginaElenco(), PaginaAttivita(), PaginaAvvisi(), PaginaGestione()]

COMANDI = [
    Comando("scadenza scadenze scadenzario attività generica inserire aggiungere nuova certificato contratto verifica "
            "periodica", "+ Nuova attività", "Scadenzario › Scadenze generiche", "scadenzario:scadenza_nuova",
            permesso=_gestisce_categorie, chi=CHI_CATEGORIA),
    Comando("rinnovare rinnovo rinnovata rinnovato attività scadenza scaduta controllo eseguito fatto oggi",
            "✓ Rinnovato oggi", "Scadenzario › Scadenze generiche", "scadenzario:elenco", query="?stato=scadute",
            permesso=_gestisce_categorie, chi=CHI_CATEGORIA),
    Comando("rinnovo allegato allegare certificato data diversa note controllo registrare scadenza attività",
            "Registra", "Scadenzario › Scadenze generiche › scheda dell'attività › «Rinnovo con altra data, note o "
            "allegato»", "scadenzario:elenco", permesso=_gestisce_categorie, chi=CHI_CATEGORIA, minimo=3),
    Comando("responsabile responsabili assegnare assegno assegna attività scadenze blocco insieme",
            "Assegna il responsabile", "Scadenzario › Scadenze generiche › seleziona le righe › «Cosa fare»",
            "scadenzario:elenco", query="?senza=responsabile", permesso=_gestisce_categorie, chi=CHI_CATEGORIA),
    Comando("destinatari avvisi avviso mail email indirizzi riceve ricevono attività scadenza scadenze",
            "Aggiungi destinatari degli avvisi", "Scadenzario › Scadenze generiche › seleziona le righe › «Cosa fare»",
            "scadenzario:elenco", query="?senza=destinatari", permesso=_gestisce_categorie, chi=CHI_CATEGORIA),
    Comando("sospendere sospendo sospendi attività scadenza scadenze serve più disattivare",
            "Sospendi", "Scadenzario › Scadenze generiche › seleziona le righe › «Cosa fare»", "scadenzario:elenco",
            permesso=_gestisce_categorie, chi=CHI_CATEGORIA),
    Comando("esportare esporto excel xlsx scaricare scarico scadenze generiche attività elenco", "Excel",
            "Scadenzario › Scadenze generiche", "scadenzario:elenco", permesso=_usa_modulo),
    Comando("categoria categorie scadenze scadenzario nuova creare riepilogo mensile", "+ Nuova categoria",
            "Scadenzario › Categorie", "scadenzario:categorie", permesso=_pannello, chi=CHI_PANNELLO),
    Comando("avvisi avviso mail inviati partiti prossimo invio anteprima scadenze scadenzario", "Avvisi",
            "Scadenzario › Avvisi", "scadenzario:avvisi", permesso=_vede_avvisi, chi=CHI_CATEGORIA),
    Comando("collegare collego collega unire unisci attività scadenza scadenze certificazione modulo",
            "Collega", "Scadenzario › Collega", "scadenzario:collega_elenco", permesso=_gestisce_categorie,
            chi=CHI_CATEGORIA),
    Comando("scadenzario pannello regole visibilità permessi vede vedere gestisce scadenze ruolo",
            "Gestione", "Scadenzario › Gestione scadenzario", "scadenzario:gestione", permesso=_pannello,
            chi=CHI_PANNELLO),
]
