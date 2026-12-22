"""La classificazione impara dalle decisioni salvate. AI mockata."""
from __future__ import annotations

import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.urls import reverse

from ai_assistant.models import AiProposta
from anomalie.tests_qualita import QualitaBase

User = get_user_model()


@patch("anomalie.views._has_table", return_value=True)
class ClassificazioneImparaTests(QualitaBase):
    def test_proposta_e_decisione_della_scheda(self, _ht):
        admin = User.objects.create_superuser(username="cls-ai", password="pass12345", email="c@x.it")
        self.client.force_login(admin)
        aid = self.add()
        risposta = json.dumps({"tipo_difetto": self.graffi.nome, "gravita": "MINORE"})
        with patch("anomalie.ai_copilota._chiama_ai", return_value=risposta):
            r = self.client.post(reverse("api_anomalie_qualita_copilota"), data=json.dumps({"local_id": aid}), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        self.client.post(reverse("api_anomalie_qualita"), data=json.dumps({"local_id": aid, "tipo_difetto": self.graffi.pk, "gravita": "MAGGIORE"}),
                         content_type="application/json")
        p = AiProposta.objects.get(azione="classificazione")
        self.assertEqual((p.esito, p.campi_corretti), (AiProposta.MODIFICATA, ["gravita"]))
