-- One row per payment per invoice line. A client pays an invoice and not a person, so
-- cash by timekeeper only exists once each payment is spread over the lines it paid.
CREATE TABLE gold.fact_collection (
    payment_id            VARCHAR(20) NOT NULL,
    invoice_id            VARCHAR(20) NOT NULL,
    entry_id              VARCHAR(20) NOT NULL,
    timekeeper_key        BIGINT      NOT NULL,
    matter_key            BIGINT      NOT NULL,
    paid_on               DATE        NOT NULL,
    invoice_date          DATE        NOT NULL,
    collected_cents       BIGINT      NOT NULL
);
GO
ALTER TABLE gold.fact_collection ADD CONSTRAINT pk_fact_collection PRIMARY KEY NONCLUSTERED (payment_id, entry_id) NOT ENFORCED;
GO
ALTER TABLE gold.fact_collection ADD CONSTRAINT fk_fact_collection_timekeeper FOREIGN KEY (timekeeper_key) REFERENCES gold.dim_timekeeper (timekeeper_key) NOT ENFORCED;
GO
ALTER TABLE gold.fact_collection ADD CONSTRAINT fk_fact_collection_matter FOREIGN KEY (matter_key) REFERENCES gold.dim_matter (matter_key) NOT ENFORCED;
