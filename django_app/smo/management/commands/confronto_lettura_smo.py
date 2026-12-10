"""Prova a confronto della lettura delle SMO cartacee: modello interno contro Claude Sonnet 5.5 (n.45-47).

Prima la prova a secco (nessuna chiamata, nessun file aperto):
    python manage.py confronto_lettura_smo --prova-a-secco
Poi la prova vera (SMO_CONFRONTO_AI_ATTIVO=1 e ANTHROPIC_API_KEY nel .env; chiede conferma col costo stimato):
    python manage.py confronto_lettura_smo --out confronto_smo.xlsx
"""
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from smo import confronto_lettura as cl


class Command(BaseCommand):
    help = (f"Confronta la lettura AI di al massimo {cl.MAX_SCHEDE} SMO cartacee già trascritte: modello interno e "
            f"{cl.MODELLO_CLAUDE}, campo per campo, contro la trascrizione umana (Excel o CSV).")

    def add_arguments(self, parser):
        parser.add_argument("--schede", type=int, default=cl.MAX_SCHEDE,
                            help=f"Quante schede (1-{cl.MAX_SCHEDE}, default {cl.MAX_SCHEDE}): le trascritte più di recente.")
        parser.add_argument("--ids", default="", help="Id delle SMO cartacee separati da virgola, al posto delle più recenti.")
        parser.add_argument("--solo", choices=cl.MODELLI, default="", help="Un modello solo (default: tutti e due).")
        parser.add_argument("--out", default="", help="File di uscita .xlsx o .csv (default confronto_lettura_smo_<data>.xlsx).")
        parser.add_argument("--prova-a-secco", action="store_true",
                            help="Mostra schede, campi e costo stimato senza chiamate esterne e senza aprire le scansioni.")
        parser.add_argument("--si", action="store_true", help="Non chiede conferma prima di partire.")

    def handle(self, *args, **opt):
        try:
            ids = [int(x) for x in opt["ids"].replace(" ", "").split(",") if x] if opt["ids"] else None
        except ValueError as e:
            raise CommandError("--ids: solo numeri separati da virgola.") from e
        modelli = (opt["solo"],) if opt["solo"] else cl.MODELLI
        try:
            elenco = cl.schede(len(ids) if ids else opt["schede"], ids)
        except cl.ConfrontoNonPossibile as e:
            raise CommandError(str(e)) from e
        a_secco = opt["prova_a_secco"]
        costo = cl.costo_stimato(len(elenco)) if "claude" in modelli else 0.0

        self.stdout.write(f"Schede da confrontare: {len(elenco)} (limite {cl.MAX_SCHEDE})")
        for c in elenco:
            self.stdout.write(f"  #{c.pk} {c.scheda.numero if c.scheda_id else ''} · P/N {c.pn} · {c.nome_file}")
        self.stdout.write(f"Campi confrontati: {len(cl.CAMPI)} — " + ", ".join(e for _, _, e, _ in cl.CAMPI))
        self.stdout.write("Modelli: " + ", ".join(modelli))
        if "claude" in modelli:
            self.stdout.write(f"Costo stimato Claude ({cl.MODELLO_CLAUDE}): al massimo circa {costo:.2f} $ "
                              f"({cl.costo_stimato(1):.3f} $ a scheda). Le scansioni ESCONO dall'azienda.")
        manca = cl.controlla(elenco, modelli, a_secco=a_secco)
        if a_secco:
            self.stdout.write(f"Interruttore SMO_CONFRONTO_AI_ATTIVO: {'acceso' if cl.attivo() else 'spento'} · "
                              f"chiave ANTHROPIC_API_KEY: {'presente' if cl.chiave_presente() else 'assente'} · "
                              f"modello interno: {'impostato' if cl.interno_disponibile() else 'non impostato'}")
            for m in manca:
                self.stdout.write(self.style.WARNING(m))
            self.stdout.write(self.style.SUCCESS("Prova a secco: nessuna chiamata, nessuna scansione aperta."))
            return
        if manca:
            raise CommandError(" ".join(manca))
        if not opt["si"]:
            risposta = input(f"Partire con {len(elenco)} schede (costo stimato {costo:.2f} $)? Scrivi SI: ")
            if risposta.strip().upper() != "SI":
                self.stdout.write("Annullato.")
                return

        def avanzamento(n, tot, c):
            self.stdout.write(f"  {n}/{tot} letta #{c.pk}")

        try:
            esito = cl.esegui(elenco, modelli, avanzamento=avanzamento)
        except cl.ConfrontoNonPossibile as e:
            raise CommandError(str(e)) from e
        out = opt["out"] or f"confronto_lettura_smo_{timezone.localtime():%Y%m%d_%H%M}.xlsx"
        cl.scrivi(esito, out)
        for r in esito.riepilogo():
            perc = "—" if r["percentuale"] is None else f"{r['percentuale']}%"
            self.stdout.write(f"{r['modello']}: {r['giusti']}/{r['campi']} campi giusti ({perc}), "
                              f"{r['errori']} schede non riuscite, {r['secondi']} s")
        if "claude" in modelli:
            self.stdout.write(f"Token Claude {esito.token_in} in / {esito.token_out} out ≈ "
                              f"{cl.costo_reale(esito.token_in, esito.token_out):.2f} $")
        self.stdout.write(self.style.SUCCESS(f"Risultato in {out}"))
