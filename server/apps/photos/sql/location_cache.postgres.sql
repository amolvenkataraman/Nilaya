-- The photo heat map: photos per rounded spot, library, year and "on a plane" (Postgres: a materialized view,
-- refreshed by photos.models.refresh_photo_matviews). Screenshots, hidden photos, Trash and broken GPS
-- (0, 0) are left out.
CREATE MATERIALIZED VIEW photos_photo_location_cache AS 
SELECT photos_photo.library_id,
    round(photos_photo.latitude::numeric, 5) AS lat,
    round(photos_photo.longitude::numeric, 5) AS lng,
    photos_photo.altitude >= 2000::double precision AS on_plane,
    EXTRACT(year FROM photos_photo.date_taken) AS dt_year,
    count(*) AS cnt
FROM photos_photo
WHERE photos_photo.kind = 'photo' AND NOT photos_photo.hidden AND trashed_at IS NULL AND photos_photo.latitude IS NOT NULL AND photos_photo.longitude IS NOT NULL AND photos_photo.latitude <> 0 AND photos_photo.longitude <> 0
GROUP BY photos_photo.library_id, (round(photos_photo.latitude::numeric, 5)), (round(photos_photo.longitude::numeric, 5)),
         (EXTRACT(year FROM photos_photo.date_taken)), (photos_photo.altitude >= 2000::double precision)
HAVING round(photos_photo.latitude::numeric, 5) <> 0::numeric OR round(photos_photo.longitude::numeric, 5) <> 0::numeric
 WITH DATA;
CREATE UNIQUE INDEX photos_location_cache_uniq
    ON photos_photo_location_cache (library_id, lat, lng, on_plane, dt_year);
