-- One row per invoice line. standard_cents is repeated from the time entry so that
-- realization on billed work needs no join between facts.
CREATE TABLE gold.fact_billing (
    invoice_id            VARCHAR(20) NOT NULL,
    entry_id              VARCHAR(20) NOT NULL,
    timekeeper_key        BIGINT      NOT NULL,
    matter_key            BIGINT      NOT NULL,
    invoice_date          DATE        NOT NULL,
    worked_on             DATE        NOT NULL,
    standard_cents        BIGINT      NOT NULL,
    billed_cents          BIGINT      NOT NULL
);
GO
ALTER TABLE gold.fact_billing ADD CONSTRAINT pk_fact_billing PRIMARY KEY NONCLUSTERED (invoice_id, entry_id) NOT ENFORCED;
GO
ALTER TABLE gold.fact_billing ADD CONSTRAINT fk_fact_billing_timekeeper FOREIGN KEY (timekeeper_key) REFERENCES gold.dim_timekeeper (timekeeper_key) NOT ENFORCED;
GO
ALTER TABLE gold.fact_billing ADD CONSTRAINT fk_fact_billing_matter FOREIGN KEY (matter_key) REFERENCES gold.dim_matter (matter_key) NOT ENFORCED;
