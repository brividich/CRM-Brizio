from django.apps import AppConfig


class AnagraficaConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "anagrafica"
    verbose_name = "Anagrafica"

    def ready(self):
        # Scadenze HR ricalcolate a ogni modifica dei dati da cui dipendono.
        from .segnali_scadenze import collega

        collega()
        # Capo e team (regola unica): cache e copia nelle schede sempre allineate.
        from .segnali_capi import collega as collega_capi

        collega_capi()
        # Struttura della Qualità: «Responsabilità del reparto» generata dal reparto.
        from .segnali_struttura import collega as collega_struttura

        collega_struttura()
        # Livelli sulle mansioni con competenze: ricalcolati da soli (competenze, regole, qualifiche).
        from .segnali_competenze import collega as collega_competenze

        collega_competenze()
        # Macchine qualificate MOD.128: un OdL non programmato chiuso chiede la valutazione.
        from .services.mpq_macchine import collega_segnali as collega_mpq_macchine

        collega_mpq_macchine()
        # Organigrammi ufficiali generati dai dati: bozza riallineata quando cambiano i ruoli.
        from .segnali_organigramma import collega as collega_organigramma

        collega_organigramma()
        # Codice fiscale inserito o corretto in scheda: riportato sui contratti già registrati.
        from .segnali_contratti import collega as collega_contratti

        collega_contratti()
        # Coefficienti delle mansioni: ripartiti da soli quando una mansione entra o esce.
        # Costo orario: ricalcolato quando cambia una voce RML a mano.
        from .services import costo_orario, mansioni_coefficienti  # noqa: F401

        try:
            from .acl_bootstrap import bootstrap_anagrafica_acl_endpoints

            bootstrap_anagrafica_acl_endpoints()
        except Exception:
            return
