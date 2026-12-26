-- The local test instance's plain view (same columns as the Postgres materialized view).
CREATE VIEW photos_photo_location_cache AS
SELECT library_id,
       ROUND(latitude, 5) AS lat,
       ROUND(longitude, 5) AS lng,
       altitude >= 2000 AS on_plane,
       CAST(strftime('%Y', date_taken) AS INTEGER) AS dt_year,
       COUNT(*) AS cnt
FROM photos_photo
WHERE kind = 'photo' AND NOT hidden AND trashed_at IS NULL AND latitude IS NOT NULL AND longitude IS NOT NULL AND latitude <> 0 AND longitude <> 0
GROUP BY library_id, ROUND(latitude, 5), ROUND(longitude, 5),
         CAST(strftime('%Y', date_taken) AS INTEGER), altitude >= 2000
HAVING ROUND(latitude, 5) <> 0 OR ROUND(longitude, 5) <> 0
