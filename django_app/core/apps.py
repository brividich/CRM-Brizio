import logging

from django.apps import AppConfig
from django.db.models.signals import post_migrate

logger = logging.getLogger(__name__)


def _ensure_legacy_anagrafica_columns(sender, **kwargs):
    """Allinea le colonne extra della tabella legacy `anagrafica_dipendenti`.

    Le colonne `ruolo`/`matricola`/`attivo`... non esistono nella tabella creata
    dalla migrazione: le aggiunge `ensure_anagrafica_schema()` con un ALTER TABLE.
    Farlo qui (a migrazioni applicate, fuori da qualunque transazione di test)
    invece che pigramente alla prima richiesta evita che, sotto test, l'ALTER
    venga annullato dal rollback lasciando la cache di schema disallineata dal DB.
    Idempotente: se le colonne ci sono gia', non fa nulla.
    """
    try:
        from .legacy_anagrafica import ensure_anagrafica_schema

        ensure_anagrafica_schema()
    except Exception:  # tabella legacy assente (deploy nuovo, DB parziale): non bloccare
        logger.debug("ensure_anagrafica_schema in post_migrate non eseguito", exc_info=True)


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core"

    def ready(self):
        from . import signals  # noqa: F401
        from django.db.models import CharField, TextField

        from .lookups import Contiene

        CharField.register_lookup(Contiene)
        TextField.register_lookup(Contiene)
        from .sql_testi_fissi import collega_segnale as collega_testi_fissi

        collega_testi_fissi()
        from .dispositivi import collega_segnale

        collega_segnale()
        from .postazioni import collega_segnale as collega_segnale_postazioni

        collega_segnale_postazioni()
        from .eventi_sicurezza import collega_segnali as collega_segnali_sicurezza

        collega_segnali_sicurezza()
        from . import audit_signals
        from . import checks  # noqa: F401  (registra i system check di igiene runtime)

        # Audit automatico collegato per modello secondo core.audit_policy
        # (i modelli tecnici esclusi non hanno listener: fast-delete possibile).
        audit_signals.connect_audit_signals()

        post_migrate.connect(_ensure_legacy_anagrafica_columns, sender=self)
        _install_user_full_name()

        from .permessi.segnali import collega_segnali
        from .permessi.variazioni import collega_segnali as collega_variazioni

        collega_segnali()
        collega_variazioni()

        # Registro «Mail inviate»: ogni EmailMessage.send del portale lascia la sua riga.
        from .mail_registro import installa as installa_registro_mail

        installa_registro_mail()
        # Persone che hanno chiesto di non ricevere mail: cache svuotata a ogni modifica della scheda.
        from .mail_esclusioni import collega_segnali as collega_segnali_mail_esclusioni

        collega_segnali_mail_esclusioni()


def _user_get_full_name(self) -> str:
    """Nominativo dell'utente nel formato unico del portale: ``COGNOME NOME``.

    Gli utenti nascono da ``utenti.nome`` (displayName AD, già «Cognome Nome")
    spezzato da ``core.legacy_utils._split_name``: ``first_name`` contiene quindi
    il cognome. Si tiene l'ordine salvato e si uniforma il maiuscolo."""
    from .naming import normalizza_parte

    return normalizza_parte(f"{self.first_name} {self.last_name}")


def _install_user_full_name():
    """Tutti i nominativi utente del portale (tendine, assegnatari, email...) passano
    da ``User.get_full_name()``: qui lo si allinea a ``core.naming`` invece di
    ritoccare ogni template. Lo username resta il fallback dove il nome manca."""
    from django.contrib.auth import get_user_model

    get_user_model().get_full_name = _user_get_full_name
