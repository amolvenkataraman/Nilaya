-- The local test instance's plain view (same columns as the Postgres materialized view).
CREATE VIEW photos_photo_daily AS
SELECT album_id || '-' || date(date_taken, 'localtime', '-5 hours') AS id,
       album_id,
       date(date_taken, 'localtime', '-5 hours') AS day,
       sum(CASE WHEN video THEN 0 ELSE 1 END) AS photos,
       sum(CASE WHEN video THEN 1 ELSE 0 END) AS videos,
       coalesce(sum(size), 0) AS size_kb,
       coalesce(sum(size_total), 0) AS size_total_kb,
       coalesce(sum(CASE WHEN video THEN length ELSE 0 END), 0) AS length_s
FROM photos_photo
WHERE kind = 0 AND NOT hidden AND date_taken IS NOT NULL
GROUP BY album_id, date(date_taken, 'localtime', '-5 hours')
