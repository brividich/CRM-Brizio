-- Ticket IT-2026-0040 — annullo degli OdL preventivi creati dal vecchio generatore
-- (regole di manutenzione, ago-set 2026) e mai chiusi: la manutenzione programmata
-- oggi vive nei Piani e si registra da «Scadenze». Esclusi gli OdL collegati a una
-- scadenza (MaintenanceOccurrence). Al 14/12/2026 in prod: 202 aperti, ~199 da annullare.
-- Da lanciare su PortaleNovicrom_PROD con un utente che può scrivere.
-- 1) ANTEPRIMA: eseguire solo questo blocco e controllare il numero.
SELECT COUNT(*) AS da_annullare, COUNT(DISTINCT wo.asset_id) AS asset
FROM assets_workorder wo
WHERE wo.status = 'OPEN' AND wo.kind = 'PREVENTIVE' AND wo.origin = 'PERIODIC'
  AND wo.opened_at < '2026-10-01'
  AND NOT EXISTS (SELECT 1 FROM assets_maintenanceoccurrence o WHERE o.work_order_id = wo.id);

-- 2) ANNULLO in transazione, con una riga di log su ciascun OdL.
BEGIN TRANSACTION;

DECLARE @ids TABLE (id INT PRIMARY KEY);
INSERT INTO @ids (id)
SELECT wo.id FROM assets_workorder wo
WHERE wo.status = 'OPEN' AND wo.kind = 'PREVENTIVE' AND wo.origin = 'PERIODIC'
  AND wo.opened_at < '2026-10-01'
  AND NOT EXISTS (SELECT 1 FROM assets_maintenanceoccurrence o WHERE o.work_order_id = wo.id);

INSERT INTO assets_workorderlog (work_order_id, ts, note, author_id)
SELECT id, SYSUTCDATETIME(),
       N'Annullato: OdL del vecchio generatore, superato dai Piani di manutenzione (ticket IT-2026-0040).',
       NULL
FROM @ids;

UPDATE wo SET wo.status = 'CANCELED', wo.closed_at = SYSUTCDATETIME()
FROM assets_workorder wo JOIN @ids i ON i.id = wo.id;

SELECT @@ROWCOUNT AS annullati;   -- deve coincidere con l'anteprima
-- Se il numero torna: COMMIT; altrimenti: ROLLBACK;
-- COMMIT;
-- ROLLBACK;
