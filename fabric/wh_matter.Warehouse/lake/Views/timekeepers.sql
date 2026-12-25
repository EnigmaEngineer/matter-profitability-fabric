CREATE VIEW lake.timekeepers AS
SELECT timekeeper_id, first_name, last_name, user_principal_name, hired_on, load_date
FROM lh_matter.silver.timekeepers;
