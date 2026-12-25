-- Whole years around every date in the facts. Recursive queries do not run on Fabric, so
-- the day numbers come from crossing ten digits four times. That is 27 years.
CREATE VIEW build.calendar AS
WITH digit AS (
    SELECT v.n FROM (VALUES (0), (1), (2), (3), (4), (5), (6), (7), (8), (9)) AS v (n)
),
span AS (
    SELECT
        DATEFROMPARTS(YEAR(MIN(f.day)), 1, 1) AS first_day,
        DATEFROMPARTS(YEAR(MAX(f.day)), 12, 31) AS last_day
    FROM (
        SELECT e.worked_on AS day FROM gold.fact_time_entry AS e
        UNION ALL SELECT e.recorded_on FROM gold.fact_time_entry AS e
        UNION ALL SELECT b.invoice_date FROM gold.fact_billing AS b
        UNION ALL SELECT c.paid_on FROM gold.fact_collection AS c
    ) AS f
)
SELECT DATEADD(DAY, a.n + 10 * b.n + 100 * c.n + 1000 * d.n, s.first_day) AS date_day
FROM span AS s
CROSS JOIN digit AS a
CROSS JOIN digit AS b
CROSS JOIN digit AS c
CROSS JOIN digit AS d
WHERE DATEADD(DAY, a.n + 10 * b.n + 100 * c.n + 1000 * d.n, s.first_day) <= s.last_day;
