CREATE VIEW lake.clients AS
SELECT client_id, client_name, load_date
FROM lh_matter.silver.clients;
