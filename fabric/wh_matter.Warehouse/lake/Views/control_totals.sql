CREATE VIEW lake.control_totals AS
SELECT load_date, entity, row_count, total_cents
FROM lh_matter.silver.control_totals;
