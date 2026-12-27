CREATE VIEW lake.timekeeper_groups AS
SELECT timekeeper_id, practice_code, load_date
FROM lh_matter.silver.timekeeper_groups;
