"""Ricerche di Anagrafica: «Cerca o vai a…» (Ctrl+K) ed elenco corsi, precise e senza query in più.

I test fissano la regola di ordinamento dei risultati (prima codice e titolo, poi gli altri campi),
le parole in ordine libero dell'elenco corsi e il permesso calcolato una volta per richiesta.
``crea_dati`` costruisce un catalogo sintetico, anche a volumi simili alla produzione per misurare.
Solo dati sintetici.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse

from .models import AreaAziendale, CompetenzaCatalogo, Mansione, Reparto, RuoloOperativo, TipoQualifica
from .models_formazione import (
    TrainingCourse,
    TrainingCourseArgomento,
    TrainingCourseType,
    TrainingDeadline,
    TrainingEnrollment,
    TrainingInstructor,
    TrainingPlan,
    TrainingProvider,
    TrainingRequirementRule,
    TrainingSession,
)
from .models_skillmatrix import AbilitazioneMacchina, CompetenzaSkm, VoceMacchinaCatalogo

TEMI = ["Sicurezza", "Carrelli elevatori", "Antincendio", "Primo soccorso", "Qualità", "Saldatura", "Tornitura",
        "Fresatura", "Controllo dimensionale", "Ambiente", "Privacy", "Preposti", "Lavori in quota", "Gru a ponte",
        "Metrologia", "Trattamenti termici", "Verniciatura", "Programmazione CNC", "Lettura disegno",
        "Rischio chimico"]
LIVELLI = ["base", "avanzato", "aggiornamento", "specialistico", "per neoassunti"]
COMPITI = ["Set-up macchina", "Lettura disegno", "Programmazione", "Controllo dimensionale", "Cambio utensile",
           "Attrezzaggio", "Manutenzione ordinaria", "Compilazione documenti", "Gestione non conformità",
           "Movimentazione carichi", "Autocontrollo", "Avvio produzione", "Pulizia e riordino",
           "Taratura strumenti", "Uso carroponte"]
MACCHINE = ["Tornio", "Fresa", "Rettifica", "Centro di lavoro", "Saldatrice", "Forno", "Banco di controllo",
            "Magazzino", "Montaggio", "Verniciatura"]
MODALITA = ["IN_SEDE", "ESTERNO", "REMOTO", "ONLINE", "MISTO"]


def crea_dati(*, persone=20, corsi=60, edizioni=150, iscritti_per_edizione=4, mansioni=25, competenze=21,
              voci_per_mansione=6, abilitazioni=200, corsi_con_scadenze=8) -> dict:
    """Catalogo sintetico: corsi con edizioni e iscritti, Mansionario con competenze e abilitazioni.

    I volumi di serie sono piccoli (test veloci); con ``persone=150, corsi=600, edizioni=1500,
    iscritti_per_edizione=8, mansioni=250, competenze=210, voci_per_mansione=12, abilitazioni=2000,
    corsi_con_scadenze=40`` si arriva a volumi simili alla produzione, per misurare."""
    oggi = date(2026, 12, 1)
    piani = TrainingPlan.objects.bulk_create(
        [TrainingPlan(codice=f"PV{i:02d}", nome=f"Piano {TEMI[i % len(TEMI)]} sint {i}") for i in range(12)])
    tipi = TrainingCourseType.objects.bulk_create(
        [TrainingCourseType(nome=f"Tipo velocità sint {i}", ordine=i) for i in range(6)])
    enti = TrainingProvider.objects.bulk_create(
        [TrainingProvider(nome=f"Ente formativo sint {i:02d}") for i in range(15)])
    docenti = TrainingInstructor.objects.bulk_create(
        [TrainingInstructor(nome=f"Docente Sintetico {i:02d}", azienda=enti[i % len(enti)] if i % 2 else None,
                            ragione_sociale="" if i % 2 else f"Studio sint {i:02d}") for i in range(40)])
    qualifiche = TipoQualifica.objects.bulk_create(
        [TipoQualifica(nome=f"Patentino velocità sint {i:02d}", durata_mesi=24 if i % 2 else 0)
         for i in range(40)])

    lista_corsi = []
    for i in range(corsi):
        tema, livello = TEMI[i % len(TEMI)], LIVELLI[(i // len(TEMI)) % len(LIVELLI)]
        lista_corsi.append(TrainingCourse(
            piano=piani[i % len(piani)], tipo=tipi[i % len(tipi)] if i % 10 < 7 else None,
            ente_formativo=enti[i % len(enti)] if i % 10 < 3 else None,
            codice=f"{26000 + i}", titolo=f"{tema} {livello} sint {i}",
            descrizione=f"Corso sintetico su {tema.lower()} livello {livello}, edizione di prova numero {i}.",
            durata_ore_teorica=Decimal("4"), validita_mesi=60 if i % 3 == 0 else 0,
            obbligatorio=i % 25 == 0, is_elearning=i % 15 == 0,
            stato="ARCHIVIATO" if i % 10 == 9 else "ATTIVO", is_active=i % 20 != 19))
    lista_corsi = TrainingCourse.objects.bulk_create(lista_corsi)
    TrainingCourseArgomento.objects.bulk_create(
        [TrainingCourseArgomento(corso=c, ordine=k, argomento=f"Argomento {TEMI[(i + k) % len(TEMI)].lower()} sint {k}")
         for i, c in enumerate(lista_corsi) if i % 2 == 0 for k in (1, 2)])

    lista_edizioni = []
    for j in range(edizioni):
        corso = lista_corsi[(j * 7) % len(lista_corsi)]
        giorno = oggi - timedelta(days=j)
        docente = docenti[j % len(docenti)] if j % 3 == 0 else None
        lista_edizioni.append(TrainingSession(
            corso=corso, codice_sessione=f"{corso.codice}-{giorno:%Y%m%d}", modalita=MODALITA[j % len(MODALITA)],
            stato="ANNULLATA" if j % 17 == 0 else "PIANIFICATA", data_inizio=giorno, data_fine=giorno,
            sede=f"Aula sint {j % 5}", docente=docente,
            docente_ente=enti[j % len(enti)] if j % 3 == 1 else None,
            docente_nome="" if j % 3 else docente.nome))
    lista_edizioni = TrainingSession.objects.bulk_create(lista_edizioni)
    TrainingEnrollment.objects.bulk_create(
        [TrainingEnrollment(sessione=s, legacy_anagrafica_id=1 + (j * 3 + k) % persone)
         for j, s in enumerate(lista_edizioni) for k in range(min(iscritti_per_edizione, persone))],
        batch_size=500)
    TrainingDeadline.objects.bulk_create(
        [TrainingDeadline(corso=c, legacy_anagrafica_id=p, is_required=p % 2 == 0)
         for c in lista_corsi[1:1 + corsi_con_scadenze] for p in range(1, persone + 1)], batch_size=500)

    reparti = Reparto.objects.bulk_create([Reparto(nome=f"Reparto velocità sint {i}") for i in range(8)])
    aree = AreaAziendale.objects.bulk_create(
        [AreaAziendale(nome=f"Area velocità sint {i:02d}", reparto=reparti[i % len(reparti)]) for i in range(30)])
    ruoli = RuoloOperativo.objects.bulk_create(
        [RuoloOperativo(nome=f"Ruolo velocità sint {i:02d}") for i in range(20)])
    rischi = Mansione.objects.bulk_create([Mansione(nome=f"MANSIONE VELOCITA SINT {i:02d}") for i in range(30)])
    lista_mansioni = CompetenzaSkm.objects.bulk_create(
        [CompetenzaSkm(competenza_key=f"vel-sint-{i:04d}", display=f"{MACCHINE[i % len(MACCHINE)]} sint {i}",
                       tipo=CompetenzaSkm.TIPO_MACCHINA if i % 2 else CompetenzaSkm.TIPO_PROCESSO,
                       area=aree[i % len(aree)], reparto=aree[i % len(aree)].reparto)
         for i in range(mansioni)])
    ruoli_mansione = CompetenzaSkm.ruoli.through
    ruoli_mansione.objects.bulk_create(
        [ruoli_mansione(competenzaskm_id=m.pk, ruolooperativo_id=ruoli[i % len(ruoli)].pk)
         for i, m in enumerate(lista_mansioni)], batch_size=500)
    catalogo = CompetenzaCatalogo.objects.bulk_create(
        [CompetenzaCatalogo(nome=f"{COMPITI[i % len(COMPITI)]} sint {i}",
                            chiave=f"{COMPITI[i % len(COMPITI)].lower()} sint {i}",
                            descrizione=f"Sa svolgere {COMPITI[i % len(COMPITI)].lower()} in autonomia (sintetica {i}).")
         for i in range(competenze)])
    VoceMacchinaCatalogo.objects.bulk_create(
        [VoceMacchinaCatalogo(codice=f"VEL-{i:04d}-{k:02d}", nome=catalogo[(i * 5 + k) % len(catalogo)].nome,
                              mansione=m, catalogo=catalogo[(i * 5 + k) % len(catalogo)], ordine=k,
                              bloccante=k == 0, corso=lista_corsi[(i + k) % len(lista_corsi)] if k % 4 == 0 else None,
                              qualifica=qualifiche[(i + k) % len(qualifiche)] if k % 5 == 0 else None)
         for i, m in enumerate(lista_mansioni) for k in range(min(voci_per_mansione, len(catalogo)))],
        batch_size=500)
    viste, lista_abilitazioni = set(), []
    for n in range(abilitazioni * 3):
        chiave = (1 + n % persone, lista_mansioni[(n * 7 + n // persone) % len(lista_mansioni)].pk)
        if chiave in viste:
            continue
        viste.add(chiave)
        lista_abilitazioni.append(AbilitazioneMacchina(
            legacy_anagrafica_id=chiave[0], competenza_id=chiave[1], livello="U", in_lista=n % 5 != 0))
        if len(lista_abilitazioni) >= abilitazioni:
            break
    AbilitazioneMacchina.objects.bulk_create(lista_abilitazioni, batch_size=500)
    TrainingRequirementRule.objects.bulk_create(
        [TrainingRequirementRule(corso=lista_corsi[(i * 3) % len(lista_corsi)],
                                 mansione=rischi[i % len(rischi)] if i % 2 else None,
                                 competenza=None if i % 2 else lista_mansioni[i % len(lista_mansioni)])
         for i in range(min(80, corsi))])
    return {"corsi": lista_corsi, "edizioni": lista_edizioni, "mansioni": lista_mansioni, "catalogo": catalogo,
            "piani": piani, "tipi": tipi, "enti": enti, "docenti": docenti}


class RicercaPrecisaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dati = crea_dati()
        cls.admin = get_user_model().objects.create_superuser("ric.vel", "ric-vel@example.com", "pwd12345")

    def _req(self):
        r = RequestFactory().get("/")
        r.user = self.admin
        return r

    # ── Ctrl+K ──
    def test_ctrlk_corsi_prima_chi_ha_la_parola_nel_titolo(self):
        from .ricerca_fonti import FonteCorsi

        righe = FonteCorsi().cerca(self._req(), "sicurezza")
        # 3 corsi attivi hanno «Sicurezza» nel titolo: vengono prima di quelli che la citano solo
        # nel piano o nel programma (prima ne usciva uno a caso fra i primi 50 trovati).
        self.assertTrue(all("sicurezza" in r["label"].split(" · ", 1)[1].lower() for r in righe[:3]), righe)

    def test_ctrlk_codice_esatto_in_cima(self):
        from .ricerca_fonti import FonteCorsi, pertinenza

        righe = FonteCorsi().cerca(self._req(), "26020")
        self.assertTrue(righe[0]["label"].startswith("26020 · "))
        self.assertEqual([pertinenza("26020", "26020", "x"), pertinenza("2602", "26020", "x"),
                          pertinenza("sic", "1", "Sicurezza"), pertinenza("base", "1", "Sicurezza base"),
                          pertinenza("base sicurezza", "1", "Sicurezza base"), pertinenza("xy", "1", "Sicurezza")],
                         [0, 1, 2, 3, 4, 5])

    def test_ctrlk_edizioni_le_piu_recenti_fra_tutte(self):
        from .ricerca_fonti import FonteEdizioni

        righe = FonteEdizioni().cerca(self._req(), "sint")
        from .ricerca_fonti import edizioni_indicizzate

        piu_recente = edizioni_indicizzate().order_by("-data_inizio", "-pk").first()
        self.assertTrue(righe[0]["label"].startswith(f"{piu_recente.codice_sessione} · "), righe)

    def test_competenza_conta_tutte_le_mansioni_che_la_chiedono(self):
        from .models import CompetenzaCatalogo
        from .models_skillmatrix import CompetenzaSkm, VoceMacchinaCatalogo
        from .ricerca_fonti import FonteCompetenze

        c = CompetenzaCatalogo.objects.create(nome="Competenza Zeta prova", chiave="competenza zeta prova")
        for i, nome in enumerate(("Mansione Unicorno", "Mansione Due", "Mansione Tre")):
            m = CompetenzaSkm.objects.create(competenza_key=f"zeta-{i}", display=nome, tipo=CompetenzaSkm.TIPO_PROCESSO)
            VoceMacchinaCatalogo.objects.create(codice=f"ZETA-{i}", nome=c.nome, mansione=m, catalogo=c)
        (riga,) = FonteCompetenze().cerca(self._req(), "unicorno")
        # La parola è solo nella prima mansione, ma la competenza la chiedono tutte e tre.
        self.assertEqual(riga["sub"], "chiesta da 3 mansioni")

    def test_permesso_della_vista_una_volta_per_richiesta(self):
        from . import ricerca_fonti as rf

        req = self._req()
        req.user = get_user_model().objects.create_user("ric.norm", "ric-n@example.com", "pwd12345")
        with patch.object(rf, "_acl", return_value=True), \
                patch("anagrafica.views._helpers._can_view_formazione", return_value=True) as helper:
            self.assertEqual([rf.FonteCorsi().puo_vedere(req), rf.FonteEdizioni().puo_vedere(req),
                              rf.FonteMansioniRischio().puo_vedere(req)], [True, True, True])
        self.assertEqual(helper.call_count, 1)

    # ── Elenco corsi ──
    def _elenco(self, **params):
        self.client.force_login(self.admin)
        r = self.client.get(reverse("anagrafica:formazione_corsi_list"), params, HTTP_HX_REQUEST="true")
        self.assertEqual(r.status_code, 200)
        return r

    def test_elenco_parole_in_qualsiasi_ordine_e_avviso(self):
        r = self._elenco(q="base sicurezza")
        titoli = [c.titolo for c in r.context["page_obj"]]
        self.assertTrue(titoli)
        # Le parole possono stare anche nel piano: in cima chi le ha tutte nel titolo.
        self.assertTrue(titoli[0].lower().startswith("sicurezza base"), titoli)
        self.assertTrue(all("base" in t.lower() for t in titoli), titoli)
        self.assertTrue(r.context["ricerca_per_parole"])
        self.assertContains(r, "tutte le parole, in qualsiasi ordine")

    def test_elenco_frase_trovata_non_si_allarga_alle_parole(self):
        r = self._elenco(q="Docente Sintetico 03")
        self.assertFalse(r.context["ricerca_per_parole"])
        self.assertLess(r.context["page_obj"].paginator.count, 10)

    def test_elenco_con_filtro_prima_il_titolo(self):
        r = self._elenco(q="sicurezza", tipo=str(self.dati["tipi"][0].pk))
        primo = r.context["page_obj"][0]
        self.assertIn("sicurezza", primo.titolo.lower())
