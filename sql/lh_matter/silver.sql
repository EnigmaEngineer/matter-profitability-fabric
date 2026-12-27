-- The silver tables as the lakehouse SQL endpoint shows them. Fabric makes these itself from
-- the Delta schema, so nothing deploys this file. It gives the build and the local tests
-- something to resolve against. A test compares it with what silver.py writes.
CREATE SCHEMA silver;
GO
CREATE TABLE silver.time_entries (
    entry_id VARCHAR(8000) NULL,
    timekeeper_id VARCHAR(8000) NULL,
    matter_id VARCHAR(8000) NULL,
    worked_on DATE NULL,
    recorded_on DATE NULL,
    hours_tenths BIGINT NULL,
    stamped_rate_cents BIGINT NULL,
    worked_cents BIGINT NULL,
    narrative VARCHAR(8000) NULL,
    _row_hash VARCHAR(8000) NULL
);
GO
CREATE TABLE silver.invoices (
    invoice_id VARCHAR(8000) NULL,
    matter_id VARCHAR(8000) NULL,
    invoice_date DATE NULL,
    period_start DATE NULL,
    period_end DATE NULL,
    billed_cents BIGINT NULL,
    _row_hash VARCHAR(8000) NULL
);
GO
CREATE TABLE silver.invoice_lines (
    invoice_id VARCHAR(8000) NULL,
    entry_id VARCHAR(8000) NULL,
    worked_cents BIGINT NULL,
    billed_cents BIGINT NULL,
    _row_hash VARCHAR(8000) NULL
);
GO
CREATE TABLE silver.payments (
    payment_id VARCHAR(8000) NULL,
    invoice_id VARCHAR(8000) NULL,
    paid_on DATE NULL,
    amount_cents BIGINT NULL,
    _row_hash VARCHAR(8000) NULL
);
GO
CREATE TABLE silver.timekeepers (
    timekeeper_id VARCHAR(8000) NULL,
    first_name VARCHAR(8000) NULL,
    last_name VARCHAR(8000) NULL,
    current_title VARCHAR(8000) NULL,
    user_principal_name VARCHAR(8000) NULL,
    hired_on DATE NULL,
    load_date VARCHAR(8000) NULL
);
GO
CREATE TABLE silver.rates (
    timekeeper_id VARCHAR(8000) NULL,
    title VARCHAR(8000) NULL,
    standard_rate_cents BIGINT NULL,
    effective_from DATE NULL,
    effective_to_exclusive DATE NULL,
    entered_on DATE NULL,
    load_date VARCHAR(8000) NULL
);
GO
CREATE TABLE silver.clients (
    client_id VARCHAR(8000) NULL,
    client_name VARCHAR(8000) NULL,
    load_date VARCHAR(8000) NULL
);
GO
CREATE TABLE silver.matters (
    matter_id VARCHAR(8000) NULL,
    client_id VARCHAR(8000) NULL,
    practice_code VARCHAR(8000) NULL,
    area_iri VARCHAR(8000) NULL,
    area_label VARCHAR(8000) NULL,
    service_iri VARCHAR(8000) NULL,
    service_label VARCHAR(8000) NULL,
    responsible_timekeeper_id VARCHAR(8000) NULL,
    opened_on DATE NULL,
    closed_on DATE NULL,
    load_date VARCHAR(8000) NULL
);
GO
CREATE TABLE silver.timekeeper_groups (
    timekeeper_id VARCHAR(8000) NULL,
    practice_code VARCHAR(8000) NULL,
    load_date VARCHAR(8000) NULL
);
GO
CREATE TABLE silver.ethical_walls (
    wall_id VARCHAR(8000) NULL,
    matter_id VARCHAR(8000) NULL,
    timekeeper_id VARCHAR(8000) NULL,
    effective_from DATE NULL,
    reason VARCHAR(8000) NULL,
    load_date VARCHAR(8000) NULL
);
GO
CREATE TABLE silver.control_totals (
    load_date VARCHAR(8000) NULL,
    entity VARCHAR(8000) NULL,
    row_count BIGINT NULL,
    total_cents BIGINT NULL
);
