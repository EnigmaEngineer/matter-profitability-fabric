CREATE VIEW lake.payments AS
SELECT payment_id, invoice_id, paid_on, amount_cents
FROM lh_matter.silver.payments;
