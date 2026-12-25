-- Each payment is spread over the lines of its invoice in proportion to what was billed.
-- Rounding every share on its own leaves a few cents over. Here a line gets the running
-- total up to and including it, less the running total before it, both rounded the same
-- way. The shares then add up to the payment exactly.
CREATE VIEW build.collection AS
SELECT
    s.payment_id,
    s.invoice_id,
    s.entry_id,
    s.timekeeper_key,
    s.matter_key,
    s.paid_on,
    s.invoice_date,
    s.amount_cents * s.billed_so_far / NULLIF(s.billed_total, 0)
        - s.amount_cents * (s.billed_so_far - s.billed_cents) / NULLIF(s.billed_total, 0) AS collected_cents
FROM (
    SELECT
        p.payment_id,
        p.invoice_id,
        p.paid_on,
        p.amount_cents,
        b.entry_id,
        b.timekeeper_key,
        b.matter_key,
        b.invoice_date,
        b.billed_cents,
        SUM(b.billed_cents) OVER (
            PARTITION BY p.payment_id ORDER BY b.entry_id ROWS UNBOUNDED PRECEDING) AS billed_so_far,
        SUM(b.billed_cents) OVER (PARTITION BY p.payment_id) AS billed_total
    FROM lake.payments AS p
    LEFT JOIN gold.fact_billing AS b
        ON b.invoice_id = p.invoice_id
        AND b.billed_cents <> 0
) AS s;
