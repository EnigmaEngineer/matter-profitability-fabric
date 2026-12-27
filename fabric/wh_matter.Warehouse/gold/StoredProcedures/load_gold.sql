-- Loads the whole star from one silver load, or changes nothing.
--
-- Facts are compared with silver in full every time. A partner rate keyed in six weeks
-- late splits a period that facts already point at, so an insert only load would leave
-- those hours on the old rate for good.
CREATE PROCEDURE gold.load_gold @load_date DATE
AS
BEGIN
    DECLARE @day VARCHAR(10) = CONVERT(VARCHAR(10), @load_date, 23);
    DECLARE @problem VARCHAR(400) = NULL;

    BEGIN TRY
        BEGIN TRANSACTION;

        SELECT @problem = CONCAT('gold already holds the load of ', CONVERT(VARCHAR(10), s.load_date, 23))
        FROM gold.load_state AS s
        WHERE s.load_date > @load_date;
        IF @problem IS NOT NULL THROW 50001, @problem, 1;

        -- First, so that a second load running now fails here and not after its inserts.
        UPDATE gold.load_state SET load_date = @load_date, finished_at = SYSUTCDATETIME();
        IF NOT EXISTS (SELECT 1 FROM gold.load_state)
            INSERT INTO gold.load_state (load_date, finished_at) VALUES (@load_date, SYSUTCDATETIME());

        -- The lakehouse SQL endpoint picks up Spark's writes on its own schedule. Until it
        -- does, these views read the previous load and look perfectly healthy.
        SELECT @problem = CONCAT('silver.', MIN(s.name), ' is not showing the load of ', @day)
        FROM (
            SELECT 'control_totals' AS name, MIN(c.load_date) AS oldest, MAX(c.load_date) AS newest FROM lake.control_totals AS c
            UNION ALL SELECT 'timekeepers', MIN(t.load_date), MAX(t.load_date) FROM lake.timekeepers AS t
            UNION ALL SELECT 'rates', MIN(r.load_date), MAX(r.load_date) FROM lake.rates AS r
            UNION ALL SELECT 'matters', MIN(m.load_date), MAX(m.load_date) FROM lake.matters AS m
            UNION ALL SELECT 'clients', MIN(k.load_date), MAX(k.load_date) FROM lake.clients AS k
            UNION ALL SELECT 'timekeeper_groups', MIN(g.load_date), MAX(g.load_date) FROM lake.timekeeper_groups AS g
            UNION ALL SELECT 'ethical_walls', MIN(w.load_date), MAX(w.load_date) FROM lake.ethical_walls AS w
        ) AS s
        WHERE s.oldest IS NULL OR s.oldest <> @day OR s.newest <> @day
        HAVING COUNT(*) > 0;
        IF @problem IS NOT NULL THROW 50002, @problem, 1;

        SELECT TOP (1) @problem = CONCAT(p.problem, ': ', p.business_key)
        FROM build.source_problem AS p
        ORDER BY p.problem, p.business_key;
        IF @problem IS NOT NULL THROW 50003, @problem, 1;

        -- Matched on the date a rate took effect. When a late rate splits a period, the
        -- old row keeps its key and only its end date moves.
        UPDATE d
        SET full_name = CONCAT(t.first_name, ' ', t.last_name),
            user_principal_name = t.user_principal_name,
            title = r.title,
            standard_rate_cents = r.standard_rate_cents,
            valid_to_exclusive = COALESCE(r.effective_to_exclusive, '9999-12-31'),
            rate_entered_on = r.entered_on
        FROM gold.dim_timekeeper AS d
        INNER JOIN lake.rates AS r
            ON r.timekeeper_id = d.timekeeper_id
            AND r.effective_from = d.valid_from
        INNER JOIN lake.timekeepers AS t
            ON t.timekeeper_id = d.timekeeper_id;

        DELETE d
        FROM gold.dim_timekeeper AS d
        WHERE NOT EXISTS (
            SELECT 1 FROM lake.rates AS r
            WHERE r.timekeeper_id = d.timekeeper_id
                AND r.effective_from = d.valid_from);

        INSERT INTO gold.dim_timekeeper (
            timekeeper_id, full_name, user_principal_name, title, standard_rate_cents,
            valid_from, valid_to_exclusive, rate_entered_on)
        SELECT
            t.timekeeper_id, CONCAT(t.first_name, ' ', t.last_name), t.user_principal_name, r.title,
            r.standard_rate_cents, r.effective_from, COALESCE(r.effective_to_exclusive, '9999-12-31'),
            r.entered_on
        FROM lake.rates AS r
        INNER JOIN lake.timekeepers AS t
            ON t.timekeeper_id = r.timekeeper_id
        WHERE NOT EXISTS (
            SELECT 1 FROM gold.dim_timekeeper AS d
            WHERE d.timekeeper_id = r.timekeeper_id
                AND d.valid_from = r.effective_from);

        UPDATE d
        SET client_id = m.client_id,
            client_name = c.client_name,
            practice_code = m.practice_code,
            area_of_law = m.area_label,
            service = m.service_label,
            responsible_timekeeper_id = m.responsible_timekeeper_id,
            opened_on = m.opened_on,
            closed_on = m.closed_on
        FROM gold.dim_matter AS d
        INNER JOIN lake.matters AS m
            ON m.matter_id = d.matter_id
        INNER JOIN lake.clients AS c
            ON c.client_id = m.client_id;

        DELETE d
        FROM gold.dim_matter AS d
        WHERE NOT EXISTS (SELECT 1 FROM lake.matters AS m WHERE m.matter_id = d.matter_id);

        INSERT INTO gold.dim_matter (
            matter_id, client_id, client_name, practice_code, area_of_law, service,
            responsible_timekeeper_id, opened_on, closed_on)
        SELECT
            m.matter_id, m.client_id, c.client_name, m.practice_code, m.area_label, m.service_label,
            m.responsible_timekeeper_id, m.opened_on, m.closed_on
        FROM lake.matters AS m
        INNER JOIN lake.clients AS c
            ON c.client_id = m.client_id
        WHERE NOT EXISTS (SELECT 1 FROM gold.dim_matter AS d WHERE d.matter_id = m.matter_id);

        UPDATE g
        SET wall_id = w.wall_id,
            effective_from = w.effective_from,
            last_seen = @load_date
        FROM gold.ethical_wall AS g
        INNER JOIN (
            SELECT s.matter_id, s.timekeeper_id, MIN(s.wall_id) AS wall_id, MIN(s.effective_from) AS effective_from
            FROM lake.ethical_walls AS s
            GROUP BY s.matter_id, s.timekeeper_id
        ) AS w
            ON w.matter_id = g.matter_id
            AND w.timekeeper_id = g.timekeeper_id;

        INSERT INTO gold.ethical_wall (matter_id, timekeeper_id, wall_id, effective_from, last_seen)
        SELECT w.matter_id, w.timekeeper_id, MIN(w.wall_id), MIN(w.effective_from), @load_date
        FROM lake.ethical_walls AS w
        WHERE NOT EXISTS (
            SELECT 1 FROM gold.ethical_wall AS g
            WHERE g.matter_id = w.matter_id
                AND g.timekeeper_id = w.timekeeper_id)
        GROUP BY w.matter_id, w.timekeeper_id;

        DELETE a
        FROM gold.matter_access AS a
        WHERE NOT EXISTS (
            SELECT 1 FROM build.matter_access AS s
            WHERE s.user_principal_name = a.user_principal_name
                AND s.matter_key = a.matter_key);

        INSERT INTO gold.matter_access (user_principal_name, matter_key)
        SELECT s.user_principal_name, s.matter_key
        FROM build.matter_access AS s
        WHERE NOT EXISTS (
            SELECT 1 FROM gold.matter_access AS a
            WHERE a.user_principal_name = s.user_principal_name
                AND a.matter_key = s.matter_key);

        -- The billing system stamped a rate on every entry, so an entry with no rate
        -- period means the rate file is wrong. Dropping the hours would hide that.
        SELECT TOP (1) @problem = CONCAT(
            CASE WHEN e.timekeeper_key IS NULL THEN 'no rate in force for entry ' ELSE 'no such matter for entry ' END,
            e.entry_id)
        FROM build.time_entry AS e
        WHERE e.timekeeper_key IS NULL OR e.matter_key IS NULL
        ORDER BY e.entry_id;
        IF @problem IS NOT NULL THROW 50004, @problem, 1;

        DELETE f
        FROM gold.fact_time_entry AS f
        WHERE NOT EXISTS (
            SELECT 1 FROM build.time_entry AS s
            WHERE s.entry_id = f.entry_id
                AND s.timekeeper_key = f.timekeeper_key
                AND s.matter_key = f.matter_key
                AND s.worked_on = f.worked_on
                AND s.recorded_on = f.recorded_on
                AND s.hours_tenths = f.hours_tenths
                AND s.stamped_cents = f.stamped_cents
                AND s.standard_cents = f.standard_cents);

        INSERT INTO gold.fact_time_entry (
            entry_id, timekeeper_key, matter_key, worked_on, recorded_on, hours_tenths, stamped_cents, standard_cents)
        SELECT
            s.entry_id, s.timekeeper_key, s.matter_key, s.worked_on, s.recorded_on, s.hours_tenths, s.stamped_cents, s.standard_cents
        FROM build.time_entry AS s
        WHERE NOT EXISTS (
            SELECT 1 FROM gold.fact_time_entry AS f
            WHERE f.entry_id = s.entry_id);

        -- A line billing time from another matter would show walled work to the wrong people.
        SELECT TOP (1) @problem = CONCAT(
            CASE WHEN b.entry_matter_key IS NULL THEN 'billed entry is not in silver: '
                 WHEN b.matter_key IS NULL THEN 'invoice for a matter that does not exist: '
                 ELSE 'invoice bills time from another matter: ' END,
            b.invoice_id, ' ', b.entry_id)
        FROM build.billing AS b
        WHERE b.entry_matter_key IS NULL OR b.matter_key IS NULL OR b.entry_matter_key <> b.matter_key
        ORDER BY b.invoice_id, b.entry_id;
        IF @problem IS NOT NULL THROW 50005, @problem, 1;

        DELETE f
        FROM gold.fact_billing AS f
        WHERE NOT EXISTS (
            SELECT 1 FROM build.billing AS s
            WHERE s.invoice_id = f.invoice_id
                AND s.entry_id = f.entry_id
                AND s.timekeeper_key = f.timekeeper_key
                AND s.matter_key = f.matter_key
                AND s.invoice_date = f.invoice_date
                AND s.worked_on = f.worked_on
                AND s.standard_cents = f.standard_cents
                AND s.billed_cents = f.billed_cents);

        INSERT INTO gold.fact_billing (
            invoice_id, entry_id, timekeeper_key, matter_key, invoice_date, worked_on, standard_cents, billed_cents)
        SELECT
            s.invoice_id, s.entry_id, s.timekeeper_key, s.matter_key, s.invoice_date, s.worked_on, s.standard_cents, s.billed_cents
        FROM build.billing AS s
        WHERE NOT EXISTS (
            SELECT 1 FROM gold.fact_billing AS f
            WHERE f.invoice_id = s.invoice_id
                AND f.entry_id = s.entry_id);

        SELECT TOP (1) @problem = CONCAT('payment on an invoice that billed nothing: ', c.payment_id)
        FROM build.collection AS c
        WHERE c.collected_cents IS NULL
        ORDER BY c.payment_id;
        IF @problem IS NOT NULL THROW 50006, @problem, 1;

        DELETE f
        FROM gold.fact_collection AS f
        WHERE NOT EXISTS (
            SELECT 1 FROM build.collection AS s
            WHERE s.payment_id = f.payment_id
                AND s.invoice_id = f.invoice_id
                AND s.entry_id = f.entry_id
                AND s.timekeeper_key = f.timekeeper_key
                AND s.matter_key = f.matter_key
                AND s.paid_on = f.paid_on
                AND s.invoice_date = f.invoice_date
                AND s.collected_cents = f.collected_cents);

        INSERT INTO gold.fact_collection (
            payment_id, invoice_id, entry_id, timekeeper_key, matter_key, paid_on, invoice_date, collected_cents)
        SELECT
            s.payment_id, s.invoice_id, s.entry_id, s.timekeeper_key, s.matter_key, s.paid_on, s.invoice_date, s.collected_cents
        FROM build.collection AS s
        WHERE NOT EXISTS (
            SELECT 1 FROM gold.fact_collection AS f
            WHERE f.payment_id = s.payment_id
                AND f.entry_id = s.entry_id);

        INSERT INTO gold.dim_date (date_day, year_number, quarter_number, month_number, month_start, year_month)
        SELECT
            d.date_day, YEAR(d.date_day), DATEPART(QUARTER, d.date_day), MONTH(d.date_day),
            DATEFROMPARTS(YEAR(d.date_day), MONTH(d.date_day), 1), CONVERT(VARCHAR(7), d.date_day, 23)
        FROM build.calendar AS d
        WHERE NOT EXISTS (SELECT 1 FROM gold.dim_date AS g WHERE g.date_day = d.date_day);

        -- The totals were counted from the bronze files. Rows and cents both have to match.
        SELECT TOP (1) @problem = CONCAT(
            r.entity, ' does not tie to bronze. rows off by ', COALESCE(CAST(r.rows_off AS VARCHAR(20)), 'unknown'),
            ', cents off by ', COALESCE(CAST(r.cents_off AS VARCHAR(20)), 'unknown'))
        FROM build.reconciliation AS r
        WHERE r.rows_off IS NULL OR r.rows_off <> 0 OR r.cents_off <> 0
        ORDER BY r.entity;
        IF @problem IS NOT NULL THROW 50007, @problem, 1;

        COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        THROW;
    END CATCH;
END;
