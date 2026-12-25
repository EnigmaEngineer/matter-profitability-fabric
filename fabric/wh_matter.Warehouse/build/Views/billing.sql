CREATE VIEW build.billing AS
SELECT
    l.invoice_id,
    l.entry_id,
    e.timekeeper_key,
    m.matter_key,
    e.matter_key AS entry_matter_key,
    i.invoice_date,
    e.worked_on,
    e.standard_cents,
    l.billed_cents
FROM lake.invoice_lines AS l
INNER JOIN lake.invoices AS i
    ON i.invoice_id = l.invoice_id
LEFT JOIN gold.dim_matter AS m
    ON m.matter_id = i.matter_id
LEFT JOIN gold.fact_time_entry AS e
    ON e.entry_id = l.entry_id;
