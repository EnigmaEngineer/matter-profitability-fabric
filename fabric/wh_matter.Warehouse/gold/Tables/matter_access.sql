-- Who may see what, one row per login per matter. The model's role reads this and nothing
-- else, so a pair that is missing for any reason is a matter that stays hidden.
CREATE TABLE gold.matter_access (
    user_principal_name    VARCHAR(320) NOT NULL,
    matter_key             BIGINT       NOT NULL
);
GO
ALTER TABLE gold.matter_access ADD CONSTRAINT pk_matter_access PRIMARY KEY NONCLUSTERED (user_principal_name, matter_key) NOT ENFORCED;
GO
ALTER TABLE gold.matter_access ADD CONSTRAINT fk_matter_access_matter FOREIGN KEY (matter_key) REFERENCES gold.dim_matter (matter_key) NOT ENFORCED;
