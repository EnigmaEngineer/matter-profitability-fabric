-- The reason stays in the lakehouse. It can say what the wall is there to keep quiet.
CREATE VIEW lake.ethical_walls AS
SELECT wall_id, matter_id, timekeeper_id, effective_from, load_date
FROM lh_matter.silver.ethical_walls;
