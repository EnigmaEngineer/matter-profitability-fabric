CREATE VIEW lake.invoice_lines AS
SELECT invoice_id, entry_id, worked_cents, billed_cents
FROM lh_matter.silver.invoice_lines;
