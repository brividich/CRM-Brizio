"""Conversazione, fase 2: menzioni e mail unica, citazioni, compiti da un messaggio, non letti per OP. Dati sintetici."""
from __future__ import annotations

import json
from datetime import timedelta
from unittest.mock import patch

from django.test import RequestFactory
from django.utils import timezone

from anomalie import conversazione as cv
from anomalie import conversazione_avvisi as avvisi
from anomalie import flusso_views
from anomalie import incaricati as inc
from anomalie.conversazione_models import AnomaliaLettura, AnomaliaMessaggio
from anomalie.modifica_op import _rinomina_collegati
from anomalie.quality_models import (AnomaliaAffidataInAttesa, AnomaliaCompito, AnomaliaOpIncaricato,
                                     AnomaliaSchedaQualita)
from anomalie.tests_conversazione import ConversazioneTests as _Base
from anomalie.tests_rdc_attesa import OP
from core.models import Profile

PERSONE = {6: "Neri Piero", 7: "Rossi Anna", 8: "Bianchi Ugo", 9: "Verdi Lia"}


def _persona(uid):
    try:
        return {"id": int(uid), "nome": PERSONE[int(uid)]}
    except (KeyError, TypeError, ValueError):
        return None


class ConversazioneFase2Tests(_Base):
    def setUp(self):
        super().setUp()
        Profile.objects.create(user=self.mario, legacy_user_id=7)
        Profile.objects.create(user=self.qualita, legacy_user_id=8)
        self.mail, self.notifiche = [], []
        self._p3 = [
            patch("anomalie.incaricati.persona", side_effect=_persona),
            patch("anomalie.incaricati.puo_essere_citato", side_effect=lambda uid: int(uid) != 6),
            patch("anomalie.conversazione_avvisi._in_carico", return_value=[7, 8]),
            patch("anomalie.conversazione_avvisi._invia_notifica", side_effect=lambda **k: self.notifiche.append(k)),
            patch("anomalie.views._request_legacy_user_id",
                  side_effect=lambda r: {self.mario.pk: 7, self.qualita.pk: 8}.get(r.user.pk)),
            patch("anomalie.automazioni_service.contatto_operatore",
                  side_effect=lambda uid: (f"p{uid}@example.invalid", PERSONE.get(int(uid), ""))),
            patch("anomalie.automazioni_service.op_portal_link", return_value="https://hub.example.invalid/x"),
            patch("anomalie.automazioni_service._send", side_effect=lambda **k: self.mail.append(k) or True),
        ]
        for p in self._p3:
            p.start()

    def tearDown(self):
        for p in self._p3:
            p.stop()
        super().tearDown()

    def _manda(self, minuti=11):
        return inc.invia_affidate_in_attesa(now=timezone.now() + timedelta(minutes=minuti))

    def test_citato_e_chi_ha_in_carico_in_una_mail_sola(self):
        _, d = self._scrivi(self.mario, anomalia_id=self.aid, testo="@Bianchi Ugo guarda la bava", menzioni="[8]")
        self.assertEqual(d["avvisi"], {"citati": ["Bianchi Ugo"], "non_vedono": []})
        self.assertEqual(d["voce"]["menzioni"], ["Bianchi Ugo"])
        self.assertEqual([n["legacy_user_id"] for n in self.notifiche], [8])
        self._scrivi(self.mario, op_id=OP, testo="@Bianchi Ugo consegna venerdì", menzioni="[8]")
        # Chi scrive non avvisa sé stesso, e nessuno riceve due righe per lo stesso messaggio.
        self.assertEqual(list(AnomaliaAffidataInAttesa.objects.values_list("legacy_user_id", flat=True)), [8, 8])
        self.assertEqual(self._manda(9)["inviate"], 0)
        self.assertEqual(self._manda()["inviate"], 1)
        self.assertEqual((self.mail[0]["kind"], self.mail[0]["to"]), ("messaggi", ["p8@example.invalid"]))
        corpo = "\n".join(self.mail[0]["lines"])
        self.assertIn("guarda la bava", corpo)
        self.assertIn("Generale OP", corpo)
        self.assertEqual(self._manda(40)["inviate"], 0)

    def test_menzione_solo_se_il_nome_e_nel_testo(self):
        _, d = self._scrivi(self.mario, anomalia_id=self.aid, testo="Ciao a tutti", menzioni="[8, 99, \"x\"]")
        self.assertEqual((d["voce"]["menzioni"], self.notifiche), ([], []))
        self.assertEqual(avvisi.menzioni_nel_testo("non json", "@Bianchi Ugo"), [])

    def test_chi_non_vede_l_op_non_riceve_il_testo(self):
        # Verdi Lia (9) non ha un accesso al portale: non vede l'OP.
        _, d = self._scrivi(self.mario, op_id=OP, testo="@Verdi Lia ciao", menzioni="[9]")
        self.assertEqual(d["avvisi"], {"citati": [], "non_vedono": ["Verdi Lia"]})
        self.assertEqual((self.notifiche, AnomaliaAffidataInAttesa.objects.count()), ([], 0))

    def test_citato_non_abilitato_a_gestione_anomalie(self):
        _, d = self._scrivi(self.mario, op_id=OP, testo="@Neri Piero ciao", menzioni="[6]")
        self.assertEqual((d["voce"]["menzioni"], self.notifiche), ([], []))

    def test_notifiche_spente_per_tutti_lo_dice_a_chi_scrive(self):
        with patch("core.notifiche_prefs.is_category_enabled_globally", return_value=False):
            _, d = self._scrivi(self.mario, op_id=OP, testo="@Bianchi Ugo ciao", menzioni="[8]")
        self.assertEqual((d["avvisi"]["citati"], d["avvisi"]["solo_mail"]), (["Bianchi Ugo"], ["Bianchi Ugo"]))
        self.assertEqual(AnomaliaAffidataInAttesa.objects.count(), 1)  # la mail parte lo stesso

    def test_citazione_arriva_anche_con_le_notifiche_spente(self):
        from core.models import Notifica
        from core.notifiche import invia_notifica

        _, d = self._scrivi(self.mario, op_id=OP, testo="@Bianchi Ugo ciao", menzioni="[8]")
        self.assertTrue(self.notifiche[0]["ignora_preferenza"])
        self.assertNotIn("solo_mail", d["avvisi"])
        with patch("core.notifiche_prefs.should_notify", return_value=False):
            invia_notifica(8, "anomalia_da_gestire", "normale")
            self.assertEqual(Notifica.objects.filter(legacy_user_id=8).count(), 0)
            invia_notifica(8, "anomalia_da_gestire", "citato", ignora_preferenza=True)
            self.assertEqual(Notifica.objects.filter(legacy_user_id=8).count(), 1)
            with patch("core.notifiche_prefs.is_category_enabled_globally", return_value=False):
                invia_notifica(8, "anomalia_da_gestire", "citato", ignora_preferenza=True)
        self.assertEqual(Notifica.objects.filter(legacy_user_id=8).count(), 1)

    def _chiudi(self, chi=8):
        from django.db import connection

        from anomalie.mail_action_models import AnomaliaActionLog

        with connection.cursor() as cur:
            cur.execute("UPDATE anomalie SET chiudere = 1 WHERE id = %s", [self.aid])
        AnomaliaActionLog.objects.create(anomalia_id=self.aid, op_id=OP, action="chiudi", legacy_user_id=chi,
                                         user_display="x", new_status="Chiusa")

    def _interessati(self, *coppie):
        from types import SimpleNamespace

        return patch("anomalie.qualita_mail._destinatari_legacy",
                     side_effect=lambda aid, op, ruoli: [(r, SimpleNamespace(pk=u)) for r, u in coppie if r in ruoli])

    def _destinatari(self, user, **dati):
        request = RequestFactory().get("/api/anomalie/conversazione/destinatari", data=dati)
        request.user = user
        r = cv.api_destinatari(request)
        return r.status_code, json.loads(r.content)

    def test_anomalia_chiusa_avvisa_capocommessa_segnalatore_e_chi_ha_chiuso(self):
        self._chiudi(chi=8)
        # 7 scrive (è il capocommessa): restano chi ha segnalato (9) e chi ha chiuso (8).
        with self._interessati(("cc", 7), ("controllore", 9)):
            _, d = self._scrivi(self.mario, anomalia_id=self.aid, testo="Ripensandoci, da ritoccare")
        self.assertEqual(d["avvisi"], {"citati": [], "non_vedono": []})
        self.assertEqual(set(AnomaliaAffidataInAttesa.objects.values_list("legacy_user_id", "ruolo")),
                         {(9, "chiusa"), (8, "chiusa")})
        self.assertEqual(self._manda()["inviate"], 2)
        corpo = "\n".join(self.mail[0]["lines"])
        self.assertIn("Ripensandoci, da ritoccare", corpo)
        self.assertIn("Riapri anomalia", corpo)
        self.assertNotIn("in carico", corpo)

    def test_chi_ha_chiuso_ma_non_vede_piu_l_op_non_riceve(self):
        self._chiudi(chi=9)  # 9 non ha un accesso al portale
        with self._interessati(("cc", 7)):
            _, d = self._scrivi(self.mario, anomalia_id=self.aid, testo="x")
        self.assertTrue(d["avvisi"]["nessuno"])
        self.assertEqual(AnomaliaAffidataInAttesa.objects.count(), 0)

    def test_nessuno_avvisato_lo_dice_a_chi_scrive(self):
        _, d = self._scrivi(self.mario, op_id=OP, testo="Generale senza citazioni")
        self.assertTrue(d["avvisi"]["nessuno"])
        _, d = self._scrivi(self.mario, anomalia_id=self.aid, testo="In carico a Bianchi")
        self.assertNotIn("nessuno", d["avvisi"])

    def test_destinatari_prima_di_scrivere(self):
        with self._interessati(("cc", 7), ("controllore", 9)):
            _, aperta = self._destinatari(self.mario, anomalia_id=self.aid)
            self._chiudi(chi=8)
            _, chiusa = self._destinatari(self.mario, anomalia_id=self.aid)
            _, generale = self._destinatari(self.qualita, op_id=OP)
        self.assertEqual(aperta["mail"], ["Bianchi Ugo"])
        self.assertEqual([p["nome"] for p in aperta["suggeriti"]], ["Verdi Lia"])
        self.assertEqual(chiusa["mail"], ["Verdi Lia", "Bianchi Ugo"])
        self.assertEqual([(p["id"], p["ruolo"]) for p in chiusa["suggeriti"]], [(9, "l'ha segnalata"), (8, "l'ha chiusa")])
        self.assertEqual((generale["mail"], [p["id"] for p in generale["suggeriti"]]), ([], [7]))
        with patch("anomalie.views._can_view_anomalie_for_op", return_value=False):
            self.assertEqual(self._destinatari(self.mario, anomalia_id=self.aid)[0], 403)

    def test_messaggio_gia_letto_non_parte(self):
        self._scrivi(self.mario, anomalia_id=self.aid, testo="Letto subito")
        self._letto(self.qualita, {self.aid: AnomaliaMessaggio.objects.get().pk})
        out = self._manda()
        self.assertEqual((out["inviate"], out["saltate"], self.mail), (0, 1, []))

    def test_nota_interna_non_avvisa_nessuno(self):
        self._scrivi(self.qualita, anomalia_id=self.aid, testo="@Rossi Anna valutare NC", interno="1", menzioni="[7]")
        self.assertEqual((self.notifiche, AnomaliaAffidataInAttesa.objects.count()), ([], 0))

    def test_conversazione_fitta_non_rimanda_all_infinito(self):
        self._scrivi(self.mario, anomalia_id=self.aid, testo="primo")
        self._scrivi(self.mario, anomalia_id=self.aid, testo="ultimo")
        prima = AnomaliaAffidataInAttesa.objects.order_by("id").first()
        AnomaliaAffidataInAttesa.objects.filter(pk=prima.pk).update(creato_il=timezone.now() - timedelta(minutes=61))
        self.assertEqual(self._manda(0)["inviate"], 1)

    def test_affidata_e_messaggio_nella_stessa_mail(self):
        with patch("anomalie.incaricati._invia_notifica"):
            inc.avvisa(anomalia_id=self.aid2, op_id=OP, ruolo="cc", persona_id=8, chi="Rossi Anna", descrizione="Bava",
                       verifica_incarico=False)
        self._scrivi(self.mario, anomalia_id=self.aid2, testo="Te la passo")
        # Riaffidarla sostituisce solo la riga dell'affidata, non il messaggio in coda.
        with patch("anomalie.incaricati._invia_notifica"):
            inc.avvisa(anomalia_id=self.aid2, op_id=OP, ruolo="cc", persona_id=8, chi="Rossi Anna", descrizione="Bava",
                       verifica_incarico=False)
        self.assertEqual(AnomaliaAffidataInAttesa.objects.count(), 2)
        self._manda()
        self.assertEqual(len(self.mail), 1)
        self.assertEqual(self.mail[0]["kind"], "anomalia_incaricato")
        self.assertIn("Te la passo", "\n".join(self.mail[0]["lines"]))
        self.assertIn("affidata a te", "\n".join(self.mail[0]["lines"]))

    def test_cita_quota_e_sezione(self):
        AnomaliaSchedaQualita.objects.create(anomalia_id=self.aid, dettaglio_controllo={"tipo": "misura", "misure": [
            {"car": "altro", "modo": "minmax", "a": "1", "b": "2", "ril": "2.1", "dove": "car. 10 Foro"}]})

        def _collega(righe, dettagli):
            righe[0]["quote_cmm"] = ["/produzione/quota"]

        with patch("produzione.segnalazioni.per_gestione", side_effect=_collega):
            _, d = self._scrivi(self.mario, anomalia_id=self.aid, testo="Peggiora", cita="quota:0")
        self.assertEqual((d["voce"]["cita"]["tipo"], d["voce"]["cita"]["url"]), ("quota", "/produzione/quota"))
        self.assertIn("2.1", d["voce"]["cita"]["testo"])
        _, d = self._scrivi(self.mario, anomalia_id=self.aid, testo="Perché?", cita="sezione:cc")
        self.assertEqual(d["voce"]["cita"]["sez"], "cc")
        for cita in ("quota:5", "quota:x", "sezione:altro", "http://esempio.invalid"):
            self.assertEqual(self._scrivi(self.mario, anomalia_id=self.aid, testo="x", cita=cita)[0], 400, cita)
        self.assertEqual(self._scrivi(self.mario, op_id=OP, testo="x", cita="sezione:cc")[0], 400)

    def _affida(self, user, **dati):
        request = RequestFactory().post("/api/anomalie/compito", data=json.dumps(dati), content_type="application/json")
        request.user = user
        with patch("anomalie.flusso_views.puo_gestire_risposta", return_value=True), \
                patch("anomalie.flusso.avvisa_compito", return_value={"mail": True}):
            r = flusso_views.api_compito_nuovo(request)
        return r.status_code, json.loads(r.content)

    def test_compito_da_un_messaggio(self):
        self._scrivi(self.mario, anomalia_id=self.aid, testo="Va provata la spina")
        m = AnomaliaMessaggio.objects.get()
        compito = {"cosa": "Provare la spina", "persona_id": 8}
        self.assertEqual(self._affida(self.mario, local_id=self.aid, compito=compito, messaggio_id=m.pk)[0], 200)
        c = AnomaliaCompito.objects.get()
        self.assertEqual((c.messaggio_id, c.origine), (m.pk, "messaggio"))
        voci = {v["tipo"]: v for v in self._get(self.qualita)[1]["voci"]}
        self.assertEqual((voci["compito"]["messaggio_id"], voci["compito"]["per_me"], voci["compito"]["aperto"]),
                         (m.pk, True, True))
        # Il registro non lo ripete come riga grigia.
        self.assertFalse([v for v in self._get(self.qualita)[1]["voci"] if v.get("azione") == "compito"])
        AnomaliaCompito.objects.update(fatto_il=timezone.now(), fatto_da_display="Bianchi Ugo", fatto_nota="Entra")
        self.assertIn("compito_fatto", {v["tipo"] for v in self._get(self.mario)[1]["voci"]})

    def test_compito_mai_da_nota_interna_o_da_altra_anomalia(self):
        self._scrivi(self.qualita, anomalia_id=self.aid, testo="Riservata", interno="1")
        self._scrivi(self.mario, anomalia_id=self.aid2, testo="Altra")
        for m in AnomaliaMessaggio.objects.all():
            stato, _ = self._affida(self.mario, local_id=self.aid, messaggio_id=m.pk,
                                    compito={"cosa": "x", "persona_id": 8})
            self.assertEqual(stato, 404)
        self.assertEqual(AnomaliaCompito.objects.count(), 0)

    def test_non_letti_per_op(self):
        request = RequestFactory().get("/x")
        request.user = self.mario
        self._scrivi(self.qualita, anomalia_id=self.aid, testo="uno")
        self._scrivi(self.qualita, anomalia_id=self.aid2, testo="due")
        self._scrivi(self.qualita, op_id=OP, testo="tre")
        self._scrivi(self.qualita, anomalia_id=self.aid, testo="riservata", interno="1")
        self._scrivi(self.qualita, anomalia_id=self.aid_altro, testo="altro op")
        self._scrivi(self.mario, op_id=OP, testo="mio")
        self.assertEqual(cv.non_letti_per_op(request), {OP.lower(): 3, "op/2026/0999": 1})
        self._letto(self.mario, {self.aid: AnomaliaMessaggio.objects.get(testo="uno").pk})
        self.assertEqual(cv.non_letti_per_op(request)[OP.lower()], 2)

    def test_op_rinominato_porta_conversazione_e_incaricato(self):
        self._scrivi(self.mario, op_id=OP, testo="generale")
        self._letto(self.qualita, {"op": AnomaliaMessaggio.objects.get().pk})
        AnomaliaOpIncaricato.objects.create(op_id=OP, op_key=OP.lower(), ruolo="cc", legacy_user_id=7, nome="Rossi Anna")
        _rinomina_collegati(OP, "OP/2026/7777")
        self.assertEqual(AnomaliaMessaggio.objects.get().op_key, "op/2026/7777")
        self.assertTrue(AnomaliaLettura.objects.filter(thread="o:op/2026/7777").exists())
        self.assertEqual(AnomaliaOpIncaricato.objects.get().op_key, "op/2026/7777")


# Le prove della fase 1 girano già nel loro file.
for _nome in [n for n in dir(_Base) if n.startswith("test_")]:
    setattr(ConversazioneFase2Tests, _nome, None)
del _Base
