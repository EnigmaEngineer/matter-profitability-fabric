-- One row per time entry. timekeeper_key is the rate period the work was done in.
CREATE TABLE gold.fact_time_entry (
    entry_id              VARCHAR(20) NOT NULL,
    timekeeper_key        BIGINT      NOT NULL,
    matter_key            BIGINT      NOT NULL,
    worked_on             DATE        NOT NULL,
    recorded_on           DATE        NOT NULL,
    hours_tenths          BIGINT      NOT NULL,
    stamped_cents         BIGINT      NOT NULL,
    standard_cents        BIGINT      NOT NULL
);
GO
ALTER TABLE gold.fact_time_entry ADD CONSTRAINT pk_fact_time_entry PRIMARY KEY NONCLUSTERED (entry_id) NOT ENFORCED;
GO
ALTER TABLE gold.fact_time_entry ADD CONSTRAINT fk_fact_time_entry_timekeeper FOREIGN KEY (timekeeper_key) REFERENCES gold.dim_timekeeper (timekeeper_key) NOT ENFORCED;
GO
ALTER TABLE gold.fact_time_entry ADD CONSTRAINT fk_fact_time_entry_matter FOREIGN KEY (matter_key) REFERENCES gold.dim_matter (matter_key) NOT ENFORCED;
