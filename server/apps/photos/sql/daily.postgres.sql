-- Photos and videos per library and day; a day starts at 5:00 in the server's time zone ({time_zone}, filled in
-- when the migration runs). Screenshots, hidden photos and Trash are left out.
CREATE MATERIALIZED VIEW photos_photo_daily AS
SELECT library_id::text || '-' || ((date_taken AT TIME ZONE '{time_zone}') - interval '5 hours')::date::text AS id,
       library_id,
       ((date_taken AT TIME ZONE '{time_zone}') - interval '5 hours')::date AS day,
       count(*) FILTER (WHERE NOT video) AS photos,
       count(*) FILTER (WHERE video) AS videos,
       coalesce(sum(size_kb), 0) AS size_kb,
       coalesce(sum(size_total_kb), 0) AS size_total_kb,
       coalesce(sum(duration_s) FILTER (WHERE video), 0) AS length_s
FROM photos_photo
WHERE kind = 'photo' AND NOT hidden AND trashed_at IS NULL AND date_taken IS NOT NULL
GROUP BY library_id, ((date_taken AT TIME ZONE '{time_zone}') - interval '5 hours')::date
WITH DATA;
CREATE UNIQUE INDEX photos_photo_daily_uniq ON photos_photo_daily (library_id, day);
