-- One row per timekeeper per rate period. Rate and title are type 2 and come from the
-- firm's own effective dates, so a row's dates never depend on when a load ran. Name and
-- login are type 1.
CREATE TABLE gold.dim_timekeeper (
    timekeeper_key         BIGINT IDENTITY NOT NULL,
    timekeeper_id          VARCHAR(20)     NOT NULL,
    full_name              VARCHAR(200)    NOT NULL,
    user_principal_name    VARCHAR(320)    NOT NULL,
    title                  VARCHAR(50)     NOT NULL,
    standard_rate_cents    BIGINT          NOT NULL,
    valid_from             DATE            NOT NULL,
    valid_to_exclusive     DATE            NOT NULL,
    rate_entered_on        DATE            NOT NULL
);
GO
ALTER TABLE gold.dim_timekeeper ADD CONSTRAINT pk_dim_timekeeper PRIMARY KEY NONCLUSTERED (timekeeper_key) NOT ENFORCED;
GO
ALTER TABLE gold.dim_timekeeper ADD CONSTRAINT uq_dim_timekeeper UNIQUE NONCLUSTERED (timekeeper_id, valid_from) NOT ENFORCED;
