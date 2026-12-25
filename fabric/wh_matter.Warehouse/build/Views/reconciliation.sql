-- Gold against the totals silver.publish counted from bronze. An entity nobody published
-- a total for comes back null here, and the load treats null as wrong.
CREATE VIEW build.reconciliation AS
SELECT
    g.entity,
    g.row_count - c.row_count AS rows_off,
    g.total_cents - c.total_cents AS cents_off
FROM (
    SELECT 'time_entries' AS entity, COUNT_BIG(*) AS row_count, COALESCE(SUM(e.stamped_cents), 0) AS total_cents
    FROM gold.fact_time_entry AS e
    UNION ALL
    SELECT 'invoice_lines', COUNT_BIG(*), COALESCE(SUM(b.billed_cents), 0)
    FROM gold.fact_billing AS b
    UNION ALL
    SELECT 'payments', COUNT_BIG(DISTINCT p.payment_id), COALESCE(SUM(p.collected_cents), 0)
    FROM gold.fact_collection AS p
) AS g
LEFT JOIN lake.control_totals AS c
    ON c.entity = g.entity;
