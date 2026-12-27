-- Every wall this warehouse has ever been told about. A load adds to it and never takes away.
-- The export has no end date, so a wall that was lifted and a file that was cut short look
-- the same from here. A person lifts one by deleting its row after the source drops it.
CREATE TABLE gold.ethical_wall (
    matter_id        VARCHAR(20) NOT NULL,
    timekeeper_id    VARCHAR(20) NOT NULL,
    wall_id          VARCHAR(20) NOT NULL,
    effective_from   DATE        NOT NULL,
    last_seen        DATE        NOT NULL
);
GO
ALTER TABLE gold.ethical_wall ADD CONSTRAINT pk_ethical_wall PRIMARY KEY NONCLUSTERED (matter_id, timekeeper_id) NOT ENFORCED;
