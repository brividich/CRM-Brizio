"""«In attesa di ulteriori informazioni»: il capocommessa che la sceglie non riceve l'avviso a se stesso."""
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from anomalie import views as av


class AvvisoInfoRichiesteTests(SimpleTestCase):
    def _avvisa(self, chi_salva):
        richiesta = SimpleNamespace(legacy_user=SimpleNamespace(id=chi_salva), user=None)
        with (patch("anomalie.views._has_table", return_value=True),
              patch("anomalie.views._fetch_all_dict", return_value=[{"capocomessa": "ROSSI MARIO"}]),
              patch("core.legacy_models.UtenteLegacy.objects") as utenti,
              patch("anomalie.views._invia_notifica") as invia):
            utenti.filter.return_value.first.return_value = SimpleNamespace(id=7)
            av._notify_anomalia_event(richiesta, "info_richieste", 1, "OP/2026/1", "LCN00001")
        return invia

    def test_la_qualita_avvisa_il_capocommessa(self):
        self.assertEqual(self._avvisa(9).call_args.kwargs["legacy_user_id"], 7)

    def test_il_capocommessa_non_avvisa_se_stesso(self):
        self._avvisa(7).assert_not_called()
