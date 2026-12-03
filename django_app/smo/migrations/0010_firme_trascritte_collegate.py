"""Le SMO già trascritte dalla carta: il nome scritto sulla scheda si collega alla persona del portale, se è certo
(nome e cognome di un solo utente, in qualsiasi ordine). Solo dati: nessuna colonna nuova."""
from django.conf import settings
from django.db import migrations


def collega(apps, schema_editor):
    import re
    import unicodedata

    SMO = apps.get_model("smo", "SchedaModifica")
    User = apps.get_model(settings.AUTH_USER_MODEL)

    def parole(t):
        t = unicodedata.normalize("NFKD", t or "")
        t = "".join(ch for ch in t if not unicodedata.combining(ch)).upper()
        return sorted(p for p in re.split(r"[^A-Z0-9]+", t) if p)

    indice = {}
    for u in User.objects.exclude(last_name="").only("pk", "first_name", "last_name"):
        indice.setdefault(tuple(parole(f"{u.last_name} {u.first_name}")), []).append(u.pk)

    def utente(nome):
        p = parole(nome)
        if len(p) < 2 or any(len(x) < 2 for x in p):
            return None
        trovati = indice.get(tuple(p), [])
        return trovati[0] if len(trovati) == 1 else None

    for s in SMO.objects.filter(numero__startswith="SMO-C-"):
        campi = {}
        for fk, nome in (("redattore_id", "redattore_nome"), ("eseguita_da_id", "eseguita_da_nome"),
                         ("verificata_da_id", "verificata_da_nome")):
            if getattr(s, fk) is None and getattr(s, nome):
                uid = utente(getattr(s, nome))
                if uid:
                    campi[fk] = uid
        if campi:
            SMO.objects.filter(pk=s.pk).update(**campi)


class Migration(migrations.Migration):
    dependencies = [("smo", "0009_aperta_carta"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [migrations.RunPython(collega, migrations.RunPython.noop)]
