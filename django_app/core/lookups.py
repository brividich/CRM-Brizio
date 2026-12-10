"""Lookup ``contiene`` per la ricerca «Cerca o vai a…»: come ``icontains``, più veloce su SQL Server.

mssql-django traduce ``icontains`` in ``UPPER(colonna) LIKE UPPER(%s)`` con la collation del database
(``Latin1_General_CI_AS``): il confronto Unicode con regole di lingua costa molto su ogni riga. Una
ricerca senza risultati (il caso più comune, es. un cognome) legge tutta la tabella: misura del 10/12/2026
su SQL Server, 150.000 report CMM sintetici, quattro colonne, da circa 600 ms a 150 ms.

Qui le due parti restano in maiuscolo e il confronto avviene in ``Latin1_General_BIN2`` (codici dei
caratteri): stesso risultato di ``icontains`` per lettere, cifre e accenti italiani (la collation del
database è già sensibile agli accenti), senza le regole di lingua. Gli altri database usano ``icontains``.
Registrato solo su ``CharField`` e ``TextField`` (``core.apps``).
"""
from __future__ import annotations

from django.db.models.lookups import IContains, Lookup


class Contiene(IContains):
    lookup_name = "contiene"

    def as_sql(self, compiler, connection):
        # Fuori da SQL Server (e con un'espressione a destra): esattamente ``icontains``.
        return compiler.compile(IContains(self.lhs, self.rhs))

    def as_microsoft(self, compiler, connection):
        if not self.rhs_is_direct_value() or self.bilateral_transforms:
            return self.as_sql(compiler, connection)
        lhs_sql, lhs_params = Lookup.process_lhs(self, compiler, connection)
        rhs_sql, rhs_params = self.process_rhs(compiler, connection)
        sql = f"UPPER({lhs_sql}) COLLATE Latin1_General_BIN2 LIKE UPPER({rhs_sql}) ESCAPE '\\'"
        return sql, [*lhs_params, *rhs_params]
