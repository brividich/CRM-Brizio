"""Regole delle CAR per cliente, incarichi con delega, Self Audit LPT e Impostazioni a schede. Dati sintetici."""
from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from anagrafica.models import RuoloOperativo
from core.models import AccessGroup, UserOnboarding
from gestione_specifiche.models import RegistroOFI

from .acl_bootstrap import PERM_AUDIT_APPROVA, PERM_AUDIT_EDIT, PERM_AUDIT_VIEW
from .models import (AuditDocumento, AuditEsito, AuditEsterno, AzioneCorrettivaAudit, DelegaIncarico, IncaricoAudit,
                     RegolaCAR)
from .procedure_forms import CarForm
from .services import audit as audit_service
from .services import audit_esterni as S
from .services import calendario, incarichi, regole_car
from .tasks import ritardi_car
from .tests_audit import AuditBase

User = get_user_model()
OGGI = timezone.localdate


def _generale(**kw):
    dati = {"analisi_valore": 1, "analisi_unita": "MESI", "chiusura_valore": 3, "chiusura_unita": "MESI",
            "decorrenza": "RICHIESTA", "apertura": "MANUALE", **kw}
    return RegolaCAR.objects.create(ente="", **dati)


def _esterno(**kw):
    return AuditEsterno.objects.create(**{"tipo": "CLIENTE", "ente": "Cliente Alfa S.p.A.", "data_inizio": OGGI(),
                                          "en9100": True, **kw})


def _self(**kw):
    return _esterno(**{"tipo": "SELF_LPT", "ente": "LPT", "en9100": False, **kw})


def _nc(audit, utente, classe="NC_MINORE", **kw):
    return S.crea_rilievo(audit, classificazione=classe, descrizione="Registro incompleto", utente=utente, **kw)


class RegoleTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("reg_u", password="x")

    def test_senza_impostazioni_vale_la_mt_cn_11(self):
        r = regole_car.per_ente("Chiunque")
        self.assertEqual(r.termini, {"contenimento": None, "analisi": (1, "MESI"), "chiusura": (3, "MESI")})
        self.assertFalse(r.apre_da_sola("MAGGIORE"))
        self.assertIsNone(getattr(_nc(_esterno(), self.u, responsabile=self.u), "car_procedurale", None))

    def test_eccezione_eredita_e_riconosce_il_nome(self):
        _generale(contenimento_valore=5)
        RegolaCAR.objects.create(ente="Cliente", chiusura_valore=90)
        RegolaCAR.objects.create(ente="Cliente Alfa", chiusura_valore=30, apertura="SEMPRE")
        r = regole_car.per_ente("CLIENTE ALFA S.p.A.")
        self.assertEqual((r.nome, r.termini["chiusura"], r.termini["contenimento"], r.termini["analisi"]),
                         ("Cliente Alfa", (30, "GIORNI"), (5, "GIORNI"), (1, "MESI")))
        self.assertTrue(r.apre_da_sola("MINORE"))
        self.assertEqual(regole_car.per_ente("Cliente Beta").nome, "Cliente")
        self.assertEqual(regole_car.per_ente("Clientela").nome, "Regola generale")

    def test_giorni_lavorativi_saltano_weekend_e_festivi(self):
        self.assertEqual(regole_car.aggiungi(date(2026, 12, 24), 2, "LAVORATIVI"), date(2026, 12, 29))

    def test_apertura_automatica_con_termini_dal_rilievo(self):
        RegolaCAR.objects.create(ente="Cliente Alfa", contenimento_valore=2, analisi_valore=10, chiusura_valore=30,
                                 decorrenza="RILIEVO", apertura="MAGGIORI")
        inizio = OGGI() - timedelta(days=3)
        audit = _esterno(data_inizio=inizio)
        self.assertFalse(hasattr(_nc(audit, self.u, responsabile=self.u), "car_procedurale"))
        self.assertFalse(hasattr(_nc(audit, self.u, "NC_MAGGIORE"), "car_procedurale"))  # manca il responsabile
        voce = _nc(audit, self.u, "NC_MAGGIORE", responsabile=self.u)
        car = AzioneCorrettivaAudit.objects.get(registro=voce)
        self.assertEqual((car.contenimento_entro, car.analisi_entro, car.scadenza_chiusura, car.origine_esterna),
                         (inizio + timedelta(days=2), inizio + timedelta(days=10), inizio + timedelta(days=30), True))
        voce.refresh_from_db()
        self.assertEqual(voce.data_richiesta, car.scadenza_chiusura)
        # Cambiare la regola non sposta la CAR già aperta.
        RegolaCAR.objects.update(chiusura_valore=5)
        car.refresh_from_db()
        self.assertEqual(car.scadenza_chiusura, inizio + timedelta(days=30))
        # Contenimento scaduto: sollecito finché non si scrive quando è stato attuato.
        self.assertEqual(ritardi_car()[0]["motivi"], [("contenimento", car.contenimento_entro)])
        car.contenuta_il = OGGI()
        car.save()
        self.assertEqual(ritardi_car(), [])

    def test_data_chiesta_dall_ente_vince_sulla_regola(self):
        RegolaCAR.objects.create(ente="Cliente Alfa", chiusura_valore=30, apertura="SEMPRE")
        chiesta = OGGI() + timedelta(days=60)
        car = _nc(_esterno(), self.u, responsabile=self.u, data_richiesta=chiesta).car_procedurale
        self.assertEqual(car.scadenza_chiusura, chiesta)

    def test_form_usa_il_limite_della_regola(self):
        _generale(chiusura_valore=20, chiusura_unita="GIORNI")
        voce = RegistroOFI.objects.create(numero=901, data_apertura=OGGI(), tipo="NC")
        nuova = AzioneCorrettivaAudit(registro=voce, data_richiesta=OGGI())
        dati = {"versione": 0, "data_richiesta": OGGI().isoformat(), "responsabile": self.u.pk}
        form = CarForm({**dati, "scadenza_concordata": (OGGI() + timedelta(days=21)).isoformat()}, instance=nuova)
        self.assertIn("scadenza_concordata", form.errors)
        form = CarForm({**dati, "analisi_entro": (OGGI() + timedelta(days=4)).isoformat()},
                       instance=AzioneCorrettivaAudit(registro=voce, data_richiesta=OGGI()))
        self.assertTrue(form.is_valid(), form.errors)
        car = form.save()
        self.assertEqual((car.analisi_entro, car.scadenza_chiusura, car.regola_nome),
                         (OGGI() + timedelta(days=4), OGGI() + timedelta(days=20), "Regola generale"))


class AuditInternoTests(AuditBase):
    def _nc_interna(self, gravita):
        audit = self.make_audit()
        esito = AuditEsito.objects.create(audit=audit, testo_aggiuntivo="D", punti_aggiuntivi="4.1", esito="NC",
                                          gravita=gravita, evidenze="Prova", responsabile_azione=self.user)
        return audit, audit_service.sincronizza_ofi(esito)

    def test_nc_interna_apre_la_car(self):
        _generale(apertura="SEMPRE")
        _audit, voce = self._nc_interna("MINORE")
        self.assertEqual(voce.car_procedurale.responsabile, self.user)
        self.assertFalse(voce.car_procedurale.origine_esterna)

    def test_solo_maggiori_non_blocca_la_chiusura_per_le_minori(self):
        audit, _voce = self._nc_interna("MINORE")
        self.assertEqual(len(audit_service.problemi_chiusura_audit(audit)), 1)
        _generale(apertura="MAGGIORI")
        self.assertEqual(audit_service.problemi_chiusura_audit(audit), [])


class IncarichiTests(TestCase):
    def setUp(self):
        self.mso, self.altro = (User.objects.create_user(n, password="x") for n in ("mso_u", "altro_u"))

    def _puo(self, user, codice, *permessi):
        richiesta = type("R", (), {"user": user})()
        with patch("sistema_gestione.views._has_perm", side_effect=lambda _r, c: c in permessi):
            return incarichi.puo(richiesta, codice)

    def test_senza_scelta_vale_il_permesso(self):
        self.assertTrue(self._puo(self.altro, "CAR_APPROVA", PERM_AUDIT_APPROVA))
        self.assertFalse(self._puo(self.altro, "CAR_APPROVA", PERM_AUDIT_EDIT))
        self.assertFalse(self._puo(self.altro, "SELF_LIV2", PERM_AUDIT_APPROVA))

    def test_con_una_scelta_il_permesso_non_basta_piu(self):
        ruolo = RuoloOperativo.objects.create(nome="MSO sintetico", sigla="MSOX")
        IncaricoAudit.objects.create(funzione="RILIEVI_ESTERNI").ruoli_organigramma.add(ruolo)
        with patch("core.operational_roles.get_users_for_role", return_value=[self.mso]):
            self.assertTrue(self._puo(self.mso, "RILIEVI_ESTERNI"))
            self.assertFalse(self._puo(self.altro, "RILIEVI_ESTERNI", PERM_AUDIT_EDIT))

    def test_ruolo_del_portale(self):
        gruppo = AccessGroup.objects.create(code="audit-test", label="Audit test")
        IncaricoAudit.objects.create(funzione="CAR_CHIUDE").ruoli_portale.add(gruppo)
        with patch("sistema_gestione.services.incarichi._utenti_portale", return_value={self.mso.pk}):
            self.assertTrue(self._puo(self.mso, "CAR_CHIUDE"))

    def test_delega_solo_nel_periodo_e_fino_alla_revoca(self):
        IncaricoAudit.objects.create(funzione="RILIEVI_ESTERNI").persone.add(self.mso)
        d = DelegaIncarico.objects.create(funzione="RILIEVI_ESTERNI", delegato=self.altro, dal=OGGI(), al=OGGI())
        self.assertTrue(self._puo(self.altro, "RILIEVI_ESTERNI"))
        self.assertFalse(self._puo(self.altro, "CAR_CHIUDE"))
        DelegaIncarico.objects.filter(pk=d.pk).update(revocata_il=timezone.now())
        self.assertFalse(self._puo(self.altro, "RILIEVI_ESTERNI"))
        DelegaIncarico.objects.filter(pk=d.pk).update(revocata_il=None, al=OGGI() - timedelta(days=1), dal=OGGI() - timedelta(days=9))
        self.assertFalse(self._puo(self.altro, "RILIEVI_ESTERNI"))

    def test_livelli_inclusi_nelle_altre_funzioni(self):
        IncaricoAudit.objects.create(funzione="SELF_LIV2").persone.add(self.mso)
        IncaricoAudit.objects.create(funzione="SELF_RILIEVI", include=["SELF_LIV2"])
        self.assertTrue(self._puo(self.mso, "SELF_RILIEVI"))
        self.assertFalse(self._puo(self.altro, "SELF_RILIEVI", PERM_AUDIT_EDIT))


class PagineTests(TestCase):
    def setUp(self):
        self.capo = User.objects.create_superuser("imp_su", "s@example.test", "x")
        self.liv2, self.liv3, self.estraneo = (User.objects.create_user(n, password="x") for n in ("liv2", "liv3", "estraneo"))
        for u in (self.capo, self.liv2, self.liv3, self.estraneo):
            UserOnboarding.objects.create(user=u, completed=True)
        self.client.force_login(self.capo)

    def _url(self, nome, *args):
        return reverse(f"sistema_gestione:{nome}", args=args)

    def _come(self, user, *permessi):
        """Naviga come ``user`` con i soli permessi indicati; il middleware lascia passare: decide la vista."""
        self.client.force_login(user)
        for bersaglio in ("sistema_gestione.views._has_perm", "sistema_gestione.esterni_views._has_perm",
                          "sistema_gestione.procedure_views._has_perm", "sistema_gestione.fascicolo_views._has_perm"):
            p = patch(bersaglio, side_effect=lambda _r, c: c in permessi)
            p.start()
            self.addCleanup(p.stop)
        p = patch("core.middleware.resolve_acl_access", return_value={"allowed": True})
        p.start()
        self.addCleanup(p.stop)

    def test_schede_si_aprono(self):
        _esterno()
        for scheda, testo in (("generali", "escalation"), ("car", "Regola generale"), ("self", "2° livello"),
                              ("deleghe", "Nuova delega"), ("boh", "escalation")):
            self.assertContains(self.client.get(self._url("audit_impostazioni"), {"scheda": scheda}), testo)
        self.assertContains(self.client.get(self._url("audit_impostazioni_regola_nuova")), "Cliente Alfa S.p.A.")

    def test_regole_dalla_pagina(self):
        url = self._url("audit_impostazioni") + "?scheda=car"
        base = {"azione": "regola", "contenimento_unita": "GIORNI", "analisi_unita": "MESI", "chiusura_unita": "MESI",
                "analisi_valore": 1, "chiusura_valore": 4, "decorrenza": "RICHIESTA", "apertura": "SEMPRE"}
        r = self.client.post(url, {**base, "chiusura_valore": ""})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(RegolaCAR.objects.exists())
        self.assertRedirects(self.client.post(url, base), url)
        self.assertEqual(RegolaCAR.objects.get(ente="").chiusura_valore, 4)
        nuova = self._url("audit_impostazioni_regola_nuova")
        unita = {f"{t}_unita": "GIORNI" for t in RegolaCAR.TERMINI}
        self.assertContains(self.client.post(nuova, {"ente": "Cliente Alfa", **unita}), "almeno un valore")
        self.client.post(nuova, {"ente": " Cliente  Alfa ", "chiusura_valore": 30, **unita})
        eccezione = RegolaCAR.objects.get(ente="Cliente Alfa")
        self.assertContains(self.client.post(nuova, {"ente": "cliente alfa", "chiusura_valore": 9, **unita}), "già una regola")
        r = self.client.get(url)
        self.assertContains(r, "30 giorni")
        self.assertContains(r, "1 mese")
        self.client.post(self._url("audit_impostazioni_regola_elimina", eccezione.pk))
        self.assertEqual(RegolaCAR.objects.count(), 1)

    def test_incarichi_e_deleghe_dalla_pagina(self):
        ruolo = RuoloOperativo.objects.create(nome="MSO sintetico", sigla="MSOX")
        url = self._url("audit_impostazioni") + "?scheda=car"
        self.client.post(url, {"azione": "incarichi", "CAR_APPROVA": [f"r:{ruolo.pk}", f"u:{self.liv2.pk}"]})
        incarico = IncaricoAudit.objects.get(funzione="CAR_APPROVA")
        self.assertEqual((list(incarico.ruoli_organigramma.all()), list(incarico.persone.all())), ([ruolo], [self.liv2]))
        self.assertEqual(self.client.post(url, {"azione": "incarichi", "CAR_APPROVA": ["u:999999"]}).status_code, 200)
        self.assertEqual(incarico.persone.count(), 1)
        self.client.post(self._url("audit_impostazioni") + "?scheda=self", {"SELF_RILIEVI": ["g:SELF_LIV2", "g:AUDITOR_INTERNI"]})
        self.assertEqual(sorted(IncaricoAudit.objects.get(funzione="SELF_RILIEVI").include), ["AUDITOR_INTERNI", "SELF_LIV2"])
        deleghe = self._url("audit_impostazioni") + "?scheda=deleghe"
        self.client.post(deleghe, {"funzione": "RILIEVI_ESTERNI", "delegato": self.liv3.pk, "dal": OGGI().isoformat()})
        d = DelegaIncarico.objects.get()
        self.assertContains(self.client.get(deleghe), "In corso")
        self.client.post(self._url("audit_impostazioni_delega_revoca", d.pk))
        d.refresh_from_db()
        self.assertEqual(d.revocata_da, self.capo)

    def test_impostazioni_negate_senza_permesso(self):
        self._come(self.estraneo)
        with patch("core.permessi.impostazioni.impostazioni_o", return_value=False):
            for nome, metodo in (("audit_impostazioni", "get"), ("audit_impostazioni_regola_nuova", "get")):
                self.assertIn(getattr(self.client, metodo)(self._url(nome)).status_code, (302, 403))
            self.client.post(self._url("audit_impostazioni") + "?scheda=car", {"azione": "incarichi", "CAR_CHIUDE": [f"u:{self.estraneo.pk}"]})
        self.assertFalse(IncaricoAudit.objects.exists())

    def test_nc_che_apre_la_car_chiede_il_responsabile(self):
        _generale(apertura="SEMPRE")
        audit = _esterno()
        url = self._url("esterni_rilievo", audit.pk)
        self.client.post(url, {"classificazione": "NC_MINORE", "descrizione": "x"})
        self.assertFalse(RegistroOFI.objects.exists())
        r = self.client.post(url, {"classificazione": "NC_MINORE", "descrizione": "x", "responsabile": self.liv2.pk}, follow=True)
        self.assertContains(r, "CAR aperta")
        self.client.post(url, {"classificazione": "OFI", "descrizione": "y"})
        self.assertEqual((RegistroOFI.objects.count(), AzioneCorrettivaAudit.objects.count()), (2, 1))

    def test_rilievi_dei_clienti_solo_a_chi_e_incaricato(self):
        IncaricoAudit.objects.create(funzione="RILIEVI_ESTERNI").persone.add(self.liv2)
        audit = _esterno()
        url, dati = self._url("esterni_rilievo", audit.pk), {"classificazione": "OFI", "descrizione": "x"}
        self._come(self.estraneo, PERM_AUDIT_VIEW, PERM_AUDIT_EDIT)
        self.client.post(url, dati)
        self.assertFalse(RegistroOFI.objects.exists())
        self.client.force_login(self.liv2)
        self.client.post(url, dati)
        self.assertEqual(RegistroOFI.objects.count(), 1)

    def test_self_audit_dall_inizio_alla_chiusura(self):
        IncaricoAudit.objects.create(funzione="SELF_LIV2").persone.add(self.liv2)
        IncaricoAudit.objects.create(funzione="SELF_LIV3").persone.add(self.liv3)
        for funzione, gruppo in (("SELF_GESTIONE", "SELF_LIV2"), ("SELF_DOCUMENTI", "SELF_LIV3"),
                                 ("SELF_RILIEVI", "SELF_LIV2"), ("SELF_CHIUDE", "SELF_LIV3")):
            IncaricoAudit.objects.create(funzione=funzione, include=[gruppo])
        for modello, campo in ((AuditDocumento, "file"), (AuditEsterno, "rapporto")):
            storage = modello._meta.get_field(campo).storage
            p = patch.object(type(storage), "_save", lambda _s, nome, _c: nome)
            p.start()
            self.addCleanup(p.stop)
        self._come(self.liv3)
        dati = {"data_inizio": OGGI().isoformat(), "stato": "PIANIFICATO", "auditor": "Auditor Sintetico"}
        self.client.post(self._url("self_audit_nuovo"), dati)
        self.assertFalse(AuditEsterno.objects.exists())
        self.client.force_login(self.liv2)
        self.client.post(self._url("self_audit_nuovo"), dati)
        audit = AuditEsterno.objects.get()
        self.assertEqual((audit.tipo, audit.parte, audit.creato_da), ("SELF_LPT", "1P", self.liv2))
        self.assertContains(self.client.get(self._url("self_audit_elenco")), "Auditor Sintetico")
        scheda = self._url("esterni_audit", audit.pk)
        self.assertContains(self.client.get(scheda), "Registra un rilievo")
        self.client.post(self._url("esterni_rilievo", audit.pk), {"classificazione": "NC_MINORE", "descrizione": "Lampada fuori soglia"})
        voce = S.rilievi(audit).get()
        self.assertEqual(voce.fonte, "Self Audit LPT")
        self.assertEqual(self.client.get(self._url("procedura_car", voce.pk)).status_code, 200)
        pdf = {"file": SimpleUploadedFile("v.pdf", b"%PDF-1.4 prova", "application/pdf")}
        with patch("core.upload_mime.sniff_upload_mime", return_value="application/pdf"):
            self.client.post(self._url("esterni_documento_carica", audit.pk), {"tipo": "CHECKLIST", **pdf})
            self.assertFalse(audit.documenti.exists())  # 2° livello: non carica
            self.client.force_login(self.liv3)
            self.client.post(self._url("esterni_documento_carica", audit.pk),
                             {"tipo": "CHECKLIST", "file": SimpleUploadedFile("c.pdf", b"%PDF-1.4 a", "application/pdf")})
            self.client.post(self._url("esterni_rapporto_carica", audit.pk),
                             {"file": SimpleUploadedFile("v.pdf", b"%PDF-1.4 b", "application/pdf")})
        audit.refresh_from_db()
        self.assertEqual(S.problemi_chiusura(audit), [f"Apri la CAR della NC n. {voce.numero}."])
        AzioneCorrettivaAudit.objects.create(registro=voce, data_richiesta=OGGI(), responsabile=self.liv2, approvata_il=timezone.now())
        self.client.post(self._url("esterni_chiudi", audit.pk))
        audit.refresh_from_db()
        self.assertEqual(audit.stato, "CHIUSO")
        self.client.force_login(self.estraneo)
        for nome, args in (("self_audit_elenco", ()), ("esterni_audit", (audit.pk,)), ("procedura_car", (voce.pk,)),
                           ("esterni_rapporto", (audit.pk,))):
            self.assertIn(self.client.get(self._url(nome, *args)).status_code, (302, 403), nome)

    def test_incaricati_self_non_vedono_gli_audit_dei_clienti(self):
        IncaricoAudit.objects.create(funzione="SELF_LIV2").persone.add(self.liv2)
        audit = _esterno()
        self._come(self.liv2)
        self.assertIn(self.client.get(self._url("esterni_audit", audit.pk)).status_code, (302, 403))
        self.assertIn(self.client.get(self._url("esterni_audit", 999999)).status_code, (302, 403))
        self.assertEqual(self.client.get(self._url("self_audit_elenco")).status_code, 200)

    def test_self_audit_fuori_dai_conti_degli_enti_e_nel_calendario_1p(self):
        audit = _self(data_inizio=date(OGGI().year, 6, 10), ricorrenza_mesi=6)
        _nc(audit, self.capo)
        self.assertEqual(S.rilievi_esterni_recenti(date(OGGI().year, 12, 31)), [])
        self.assertEqual(S.esterni_anno(OGGI().year)["audit"], [])
        self.assertNotContains(self.client.get(self._url("esterni_elenco")), "Self Audit LPT</td>")
        voci = calendario.voci_anno(OGGI().year, OGGI(), "1P")
        self.assertEqual([v["titolo"] for v in voci], ["Self Audit LPT"] * 2)
        self.assertIn(self._url("self_audit_nuovo"), voci[1]["pianifica"])
        self.assertContains(self.client.get(self._url("self_audit_nuovo") + f"?da_audit={audit.pk}&mese=2027-01"), 'value="2027-01"')
        self.assertContains(self.client.get(self._url("audit_calendario")), "Self Audit LPT")
        self.assertContains(self.client.get(self._url("esterni_audit_nuovo")), "Audit del cliente")
        self.assertNotContains(self.client.get(self._url("esterni_audit_nuovo")), 'value="SELF_LPT"')

    def test_approvare_prorogare_e_chiudere_a_persone_diverse(self):
        IncaricoAudit.objects.create(funzione="CAR_APPROVA").persone.add(self.liv2)
        IncaricoAudit.objects.create(funzione="CAR_PROROGA").persone.add(self.liv3)
        IncaricoAudit.objects.create(funzione="CAR_CHIUDE").persone.add(self.liv3)
        voce = RegistroOFI.objects.create(numero=902, data_apertura=OGGI(), tipo="NC")
        car = AzioneCorrettivaAudit.objects.create(
            registro=voce, data_richiesta=OGGI(), responsabile=self.estraneo, causa="C", contenimento="K", azione="A",
            analizzata_il=OGGI(), evidenza_attuazione="E", evidenza_efficacia="F")
        url = self._url("procedura_car", voce.pk)
        self._come(self.liv3)
        self.client.post(url, {"azione": "approva", "versione": 0})
        car.refresh_from_db()
        self.assertIsNone(car.approvata_il)
        self.client.force_login(self.liv2)
        r = self.client.get(url)
        self.assertContains(r, "Approva analisi e azione")
        self.assertNotContains(r, "Conferma efficacia e chiudi CAR")
        self.client.post(url, {"azione": "approva", "versione": 0})
        self.client.post(url, {"azione": "chiudi", "versione": 1})
        car.refresh_from_db()
        self.assertTrue(car.approvata_il and not car.chiusa_il)
        self.client.force_login(self.liv3)
        self.client.post(url, {"azione": "proroga", "versione": 1, "proroga_al": (OGGI() + timedelta(days=200)).isoformat(), "motivo": "Attesa pezzo"})
        self.client.post(url, {"azione": "chiudi", "versione": 2})
        car.refresh_from_db()
        self.assertEqual((car.proroga_da, car.chiusa_da), (self.liv3, self.liv3))
