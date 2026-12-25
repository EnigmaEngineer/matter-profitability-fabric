CREATE VIEW lake.time_entries AS
SELECT entry_id, timekeeper_id, matter_id, worked_on, recorded_on, hours_tenths, stamped_rate_cents, worked_cents
FROM lh_matter.silver.time_entries;
