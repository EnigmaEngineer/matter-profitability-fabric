-- What has to be true of silver before it is safe to join. The warehouse accepts key
-- constraints and does not enforce them, so a repeated key arrives as doubled money.
CREATE VIEW build.source_problem AS
SELECT 'timekeeper listed twice' AS problem, t.timekeeper_id AS business_key
FROM lake.timekeepers AS t
GROUP BY t.timekeeper_id
HAVING COUNT(*) > 1
UNION ALL
-- Each would see what the other may see.
SELECT 'login shared by two timekeepers', LOWER(t.user_principal_name)
FROM lake.timekeepers AS t
GROUP BY LOWER(t.user_principal_name)
HAVING COUNT(DISTINCT t.timekeeper_id) > 1
UNION ALL
SELECT 'timekeeper with no login', t.timekeeper_id
FROM lake.timekeepers AS t
WHERE t.user_principal_name IS NULL OR LTRIM(t.user_principal_name) = ''
UNION ALL
-- A wall with a typo in it would stop nobody and look like every other wall.
SELECT 'wall around a matter that does not exist', w.wall_id
FROM lake.ethical_walls AS w
LEFT JOIN lake.matters AS m
    ON m.matter_id = w.matter_id
WHERE m.matter_id IS NULL
UNION ALL
SELECT 'wall for somebody who is not a timekeeper', w.wall_id
FROM lake.ethical_walls AS w
LEFT JOIN lake.timekeepers AS t
    ON t.timekeeper_id = w.timekeeper_id
WHERE t.timekeeper_id IS NULL
UNION ALL
SELECT 'client listed twice', c.client_id
FROM lake.clients AS c
GROUP BY c.client_id
HAVING COUNT(*) > 1
UNION ALL
SELECT 'matter listed twice', m.matter_id
FROM lake.matters AS m
GROUP BY m.matter_id
HAVING COUNT(*) > 1
UNION ALL
SELECT 'matter with no client', m.matter_id
FROM lake.matters AS m
LEFT JOIN lake.clients AS c
    ON c.client_id = m.client_id
WHERE c.client_id IS NULL
UNION ALL
SELECT 'rate for somebody who is not a timekeeper', r.timekeeper_id
FROM lake.rates AS r
LEFT JOIN lake.timekeepers AS t
    ON t.timekeeper_id = r.timekeeper_id
WHERE t.timekeeper_id IS NULL
UNION ALL
SELECT 'rate period that ends before it starts', r.timekeeper_id
FROM lake.rates AS r
WHERE r.effective_to_exclusive <= r.effective_from
UNION ALL
-- Two periods covering one day would put the same hours in the fact twice.
SELECT 'rate periods that overlap', r.timekeeper_id
FROM (
    SELECT
        s.timekeeper_id,
        s.effective_to_exclusive,
        LEAD(s.effective_from) OVER (PARTITION BY s.timekeeper_id ORDER BY s.effective_from) AS next_from
    FROM lake.rates AS s
) AS r
WHERE r.next_from IS NOT NULL
    AND (r.effective_to_exclusive IS NULL OR r.effective_to_exclusive > r.next_from);
