-- A fee earner sees the matters of their own practice groups and any matter they are
-- responsible for. A wall beats both.
--
-- effective_from is not read. A wall applies from the first load that knows about it, because
-- the next load may be a week after the day it starts.
CREATE VIEW build.matter_access AS
SELECT t.user_principal_name, m.matter_key
FROM lake.timekeepers AS t
CROSS JOIN gold.dim_matter AS m
WHERE (
        m.responsible_timekeeper_id = t.timekeeper_id
        OR EXISTS (
            SELECT 1 FROM lake.timekeeper_groups AS g
            WHERE g.timekeeper_id = t.timekeeper_id
                AND g.practice_code = m.practice_code))
    AND NOT EXISTS (
        SELECT 1 FROM gold.ethical_wall AS w
        WHERE w.timekeeper_id = t.timekeeper_id
            AND w.matter_id = m.matter_id);
