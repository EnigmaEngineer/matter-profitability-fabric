CREATE VIEW lake.invoices AS
SELECT invoice_id, matter_id, invoice_date, period_start, period_end, billed_cents
FROM lh_matter.silver.invoices;
