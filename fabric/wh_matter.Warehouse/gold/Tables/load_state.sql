-- One row. Every load updates it, and that is what stops two loads running at once.
-- Fabric only sees a conflict between updates, deletes and merges. Two loads that both
-- insert the same new rows would both commit, and no key is enforced to stop them.
CREATE TABLE gold.load_state (
    load_date    DATE         NOT NULL,
    finished_at  DATETIME2(6) NOT NULL
);
