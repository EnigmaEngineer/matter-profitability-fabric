CREATE VIEW lake.rates AS
SELECT timekeeper_id, title, standard_rate_cents, effective_from, effective_to_exclusive, entered_on, load_date
FROM lh_matter.silver.rates;
