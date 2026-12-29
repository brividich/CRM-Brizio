"""Un rifiuto deciso sul portale non diventa «Approvato» leggendo SharePoint (#10625, #10652)."""
from django.db import connection
from django.test import TestCase
from django.utils import timezone

from assenze.models import AssenzaModifica
from assenze.models import AssenzaOrigineSharePoint as Origine
from assenze.rifiuti_sovrascritti import ripristina_rifiuti
from assenze.views import _helpers
from automazioni.models import AutomationApproval, AutomationRunLog

_COLONNE = (
    "id INTEGER PRIMARY KEY, sharepoint_item_id TEXT, nome_lookup_id INTEGER, copia_nome TEXT, email_esterna TEXT, "
    "tipo_assenza TEXT, capo_reparto_id INTEGER, capo_reparto_lookup_id INTEGER, data_inizio DATETIME, "
    "data_fine DATETIME, motivazione_richiesta TEXT, salta_approvazione INTEGER, consenso TEXT, "
    "moderation_status INTEGER, approvazione_datetime DATETIME, created_datetime DATETIME, modified_datetime DATETIME"
)


class _Base(TestCase):
    def setUp(self):
        with connection.cursor() as c:
            c.execute("DROP TABLE IF EXISTS assenze")
            c.execute(f"CREATE TABLE assenze ({_COLONNE})")
        self._svuota_cache()
        self.addCleanup(self._svuota_cache)

    @staticmethod
    def _svuota_cache():
        svuota = getattr(_helpers.legacy_table_columns, "cache_clear", None)
        if svuota:
            svuota()

    def _riga(self, pk, consenso, mod, *, sul_portale=True, approvata_il=None):
        with connection.cursor() as c:
            c.execute(
                "INSERT INTO assenze (id, sharepoint_item_id, copia_nome, tipo_assenza, consenso, moderation_status, "
                "approvazione_datetime) VALUES (%s, %s, 'ROSSI MARIO', 'Ferie', %s, %s, %s)",
                [pk, str(pk + 1000), consenso, mod, approvata_il],
            )
        Origine.objects.create(assenza_id=pk, sharepoint_item_id=str(pk + 1000), creata_su_sharepoint=not sul_portale)

    def _stato(self, pk):
        with connection.cursor() as c:
            c.execute("SELECT consenso, moderation_status FROM assenze WHERE id = %s", [pk])
            return tuple(c.fetchone())


class LetturaSharePointTests(_Base):
    def _leggi(self, pk, mod_sp, *, app=True, tipo="Permesso"):
        autore = {"application": {"id": "x"}} if app else {"user": {"displayName": "Mario Rossi"}}
        item = {
            "id": str(pk + 1000), "createdBy": autore,
            "fields": {"CopiaNome": "ROSSI MARIO", "Tipoassenza": tipo, "Consenso": "Rifiutato", "_ModerationStatus": mod_sp},
        }
        _helpers._apply_sp_item_to_local(
            item, pk, assenze_cols=_helpers.legacy_table_columns("assenze"), has_dip=False, has_capi=False
        )

    def test_rifiuto_del_portale_resta_rifiuto(self):
        self._riga(1, "Rifiutato", 1)
        self._leggi(1, 0)
        self.assertEqual(self._stato(1), ("Rifiutato", 1))
        with connection.cursor() as c:  # gli altri campi si aggiornano ancora
            c.execute("SELECT tipo_assenza FROM assenze WHERE id = 1")
            self.assertEqual(c.fetchone()[0], "Permesso")

    def test_richiesta_ancora_in_attesa_segue_sharepoint(self):
        self._riga(2, "In attesa", 2)
        self._leggi(2, 0)
        self.assertEqual(self._stato(2), ("Approvato", 0))

    def test_richiesta_nata_su_sharepoint_segue_sharepoint(self):
        self._riga(3, "Approvato", 0, sul_portale=False)
        self._leggi(3, 1, app=False)
        self.assertEqual(self._stato(3), ("Rifiutato", 1))


class RipristinoTests(_Base):
    def _decisione(self, pk, status):
        rl = AutomationRunLog.objects.create(source_code="assenze", operation_type="insert", status="success")
        AutomationApproval.objects.create(
            run_log=rl, subject="s", status=status, resume_payload={"id": pk}, decided_at=timezone.now()
        )

    def test_ripristina_solo_i_casi_certi(self):
        self._riga(1, "Approvato", 0)
        self._decisione(1, "rejected")
        self._riga(2, "Approvato", 0)  # approvata davvero
        self._decisione(2, "approved")
        self._riga(3, "Approvato", 0)  # rifiutata e poi approvata dal portale
        self._decisione(3, "rejected")
        AssenzaModifica.objects.create(assenza_id=3, azione="approvata", utente="capo")
        self._riga(4, "Approvato", 0, approvata_il="2026-12-01 10:00:00")
        self._decisione(4, "rejected")
        self._riga(5, "Approvato", 0, sul_portale=False)
        self._decisione(5, "rejected")

        self.assertEqual(ripristina_rifiuti(), [1])
        self.assertEqual(self._stato(1), ("Rifiutato", 1))
        for pk in (2, 3, 4, 5):
            self.assertEqual(self._stato(pk), ("Approvato", 0))
        self.assertEqual(AssenzaModifica.objects.get(assenza_id=1).azione, "rifiutata")
        self.assertEqual(ripristina_rifiuti(), [])
