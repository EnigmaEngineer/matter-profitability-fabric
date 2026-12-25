CREATE TABLE gold.dim_date (
    date_day       DATE        NOT NULL,
    year_number    INT         NOT NULL,
    quarter_number INT         NOT NULL,
    month_number   INT         NOT NULL,
    month_start    DATE        NOT NULL,
    year_month     VARCHAR(7)  NOT NULL
);
GO
ALTER TABLE gold.dim_date ADD CONSTRAINT pk_dim_date PRIMARY KEY NONCLUSTERED (date_day) NOT ENFORCED;
