CREATE TABLE gold.dim_matter (
    matter_key                   BIGINT IDENTITY NOT NULL,
    matter_id                    VARCHAR(20)     NOT NULL,
    client_id                    VARCHAR(20)     NOT NULL,
    client_name                  VARCHAR(200)    NOT NULL,
    practice_code                VARCHAR(20)     NOT NULL,
    area_of_law                  VARCHAR(200)    NOT NULL,
    service                      VARCHAR(200)    NOT NULL,
    responsible_timekeeper_id    VARCHAR(20)     NOT NULL,
    opened_on                    DATE            NOT NULL,
    closed_on                    DATE            NULL
);
GO
ALTER TABLE gold.dim_matter ADD CONSTRAINT pk_dim_matter PRIMARY KEY NONCLUSTERED (matter_key) NOT ENFORCED;
GO
ALTER TABLE gold.dim_matter ADD CONSTRAINT uq_dim_matter UNIQUE NONCLUSTERED (matter_id) NOT ENFORCED;
