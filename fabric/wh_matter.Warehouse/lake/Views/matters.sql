CREATE VIEW lake.matters AS
SELECT matter_id, client_id, practice_code, area_label, service_label, responsible_timekeeper_id, opened_on, closed_on, load_date
FROM lh_matter.silver.matters;
