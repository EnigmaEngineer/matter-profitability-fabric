-- The as-of join. An entry belongs to the rate period that holds the day it was worked.
-- The end date is exclusive. BETWEEN would match two periods on the day a rate changes.
CREATE VIEW build.time_entry AS
SELECT
    e.entry_id,
    t.timekeeper_key,
    m.matter_key,
    e.worked_on,
    e.recorded_on,
    e.hours_tenths,
    e.worked_cents AS stamped_cents,
    -- Half a cent rounds up. Whole dollar rates never get here with a remainder.
    (e.hours_tenths * t.standard_rate_cents + 5) / 10 AS standard_cents
FROM lake.time_entries AS e
LEFT JOIN gold.dim_timekeeper AS t
    ON t.timekeeper_id = e.timekeeper_id
    AND e.worked_on >= t.valid_from
    AND e.worked_on < t.valid_to_exclusive
LEFT JOIN gold.dim_matter AS m
    ON m.matter_id = e.matter_id;
