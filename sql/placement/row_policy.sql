-- The other place the walls could go. scripts/measure_placement.py puts this on a local copy of
-- gold to compare it with the model's role, and takes it off again. It is not part of the
-- warehouse item and nothing deploys it.
--
-- USER_NAME() is the login on Fabric. The local users are made with the same names.
CREATE SCHEMA walls;
GO
-- Accounts the rule does not apply to. The load needs one, because the owner of a table is
-- filtered like anybody else. Whoever can use such an account sees the whole firm.
CREATE TABLE walls.unfiltered (name VARCHAR(320) NOT NULL);
GO
CREATE FUNCTION walls.may_see (@matter_key BIGINT)
RETURNS TABLE
WITH SCHEMABINDING
AS
RETURN
    SELECT 1 AS yes
    WHERE EXISTS (
            SELECT 1 FROM gold.matter_access AS a
            WHERE a.matter_key = @matter_key
                AND a.user_principal_name = USER_NAME())
        OR EXISTS (SELECT 1 FROM walls.unfiltered AS u WHERE u.name = USER_NAME());
GO
CREATE FUNCTION walls.is_me (@login VARCHAR(320))
RETURNS TABLE
WITH SCHEMABINDING
AS
RETURN
    SELECT 1 AS yes
    WHERE @login = USER_NAME()
        OR EXISTS (SELECT 1 FROM walls.unfiltered AS u WHERE u.name = USER_NAME());
GO
-- Every table that names a matter has to be listed. Unlike the model, nothing here follows from
-- a relationship, so a fact left out is a fact everybody can read.
CREATE SECURITY POLICY walls.matters
    ADD FILTER PREDICATE walls.may_see(matter_key) ON gold.dim_matter,
    ADD FILTER PREDICATE walls.may_see(matter_key) ON gold.fact_time_entry,
    ADD FILTER PREDICATE walls.may_see(matter_key) ON gold.fact_billing,
    ADD FILTER PREDICATE walls.may_see(matter_key) ON gold.fact_collection,
    ADD FILTER PREDICATE walls.is_me(user_principal_name) ON gold.matter_access
    WITH (STATE = ON);
