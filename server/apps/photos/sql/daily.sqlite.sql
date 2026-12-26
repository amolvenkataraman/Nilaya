-- The local test instance's plain view (same columns as the Postgres materialized view).
CREATE VIEW photos_photo_daily AS
SELECT library_id || '-' || date(date_taken, 'localtime', '-5 hours') AS id,
       library_id,
       date(date_taken, 'localtime', '-5 hours') AS day,
       sum(CASE WHEN video THEN 0 ELSE 1 END) AS photos,
       sum(CASE WHEN video THEN 1 ELSE 0 END) AS videos,
       coalesce(sum(size_kb), 0) AS size_kb,
       coalesce(sum(size_total_kb), 0) AS size_total_kb,
       coalesce(sum(CASE WHEN video THEN duration_s ELSE 0 END), 0) AS length_s
FROM photos_photo
WHERE kind = 'photo' AND NOT hidden AND trashed_at IS NULL AND date_taken IS NOT NULL
GROUP BY library_id, date(date_taken, 'localtime', '-5 hours')
