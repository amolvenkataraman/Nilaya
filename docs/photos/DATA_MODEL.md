# Photos data model

The Photos app (`apps.photos`, label `photos`): libraries of photos and videos on disk, the photos themselves,
shared albums, faces and people, screenshots, and two materialized views. Models are in
`server/apps/photos/models.py` and `screenshots/models.py`; the migrations are `0001_initial` (written from the
models), `0002_views` (the views, from `sql/`), `0003_library_keep_days`, `0004_original_raw_indexes`,
`0005_favourites_captions`, `0006_live_photos`, `0007_library_refused` and `0008_trash`.
How files become photos: [ETL_PIPELINES.md](ETL_PIPELINES.md).
Coming from v2: [../v3/DATA_MODEL.md](../v3/DATA_MODEL.md) has the renames, table by table.

```mermaid
erDiagram
    User ||--o{ Library : owns
    Library ||--o{ LibraryMember : "shared with"
    Library ||--o{ Photo : holds
    Library |o--o{ Library : "screenshots go to"
    User ||--o{ Album : owns
    Album ||--o{ AlbumMember : "shared with"
    Album ||--o{ AlbumPhoto : ""
    Photo ||--o{ AlbumPhoto : ""
    Photo ||--o{ Face : ""
    Face ||--o{ FaceAssignment : ""
    FacePerson ||--o{ FaceAssignment : ""
    Photo ||--o| ScreenshotCandidate : ""
```

A **library** is a folder of files on the server (a camera, a phone), which owners and editors fill through its
Ingest folder. An **album** is a hand-picked set of photos from libraries, shared with people or by link. Roles in
both are `owner`, `editor` (changes what's in it) and `viewer` (`ROLES`, `EDITORS`).

## Photos and screenshots

Screenshots live in libraries of their own (`Library.kind = "screenshots"`) and never show next to photos. Each
item's `Photo.kind` is copied from its library, and the default managers hide screenshots:

- `Photo.objects` returns photos only; `Photo.all_kinds` returns both (ingest's name checks, Trash, deletes).
- `LibraryMember.objects` returns memberships of photo libraries only; `LibraryMember.all_kinds` both.
- `Screenshot` is a proxy of `Photo` (same table, files and thumbnails) whose manager returns screenshots only.

So every photo page, count, map and album leaves screenshots out without having to remember to. Both managers leave
out what's in Trash (`trashed_at`) the same way. A query that reaches photos through another table (album entries,
faces) doesn't go through them, and says `photo__trashed_at=None` itself.

## `Library`

| Field | Type | Notes |
|---|---|---|
| `id` | bigint | |
| `name` | char(64) | |
| `owner` | FK → User | CASCADE; `related_name='photo_libraries'` |
| `path` | char(128), unique | the folder, ending in `/`, under `[paths] photos`; two libraries never share one |
| `split` | bool | default true: files go in `<year>/<month>/` folders; false: at the top |
| `kind` | text choice | `photos` or `screenshots` |
| `screenshots_to` | FK → Library, null | SET_NULL; a photo library's screenshot library: screenshots arriving in its Ingest go there, and photos that may be screenshots are listed for review |
| `faces` | bool | default true: faces are looked for in it; switching it off deletes its faces |
| `refused` | JSON | `[{name, why}]`: files in its Ingest that can't be opened, as the last ingest found them (`broken.py`) |

## `LibraryMember`

Subclasses the SDK's `Member` (`user`, `role`, `visible`), with `library` (CASCADE). The owner has a row too.
`visible`: shown in this person's timeline and stats (Sources). Unique (`library`, `user`). `.editing()` gives owners
and editors; a new row queues `group_faces` for the person (`receivers.library_given`).

## `Photo`

A photo or video file in a library. Its methods for reading the file and making the thumbnail are in `photofile.py`.

**Identity and files**

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | random (uuid4), not time-ordered: the photo games pick at random by id |
| `owner` | FK → User | CASCADE; who imported it |
| `library` | FK → Library | PROTECT: a library can't be deleted while it holds photos |
| `filepath` | char(512) | relative to the library's `path` |
| `orig_filepath`, `raw_filepath` | char(512), null | an original and a RAW kept next to it |
| `live_filepath`, `live_md5` | char(512), char(32), null | a Live Photo's clip kept next to it, and that file's MD5 |
| `motion_start`, `motion_size` | int, null | a motion photo's clip inside its own file: where its bytes start and how many |
| `content_id` | char(64), null | what iPhones write in both files of a Live Photo, so they find each other (`live.py`) |
| `photo_hash`, `thumbnail_hash` | char(32), null | the file's and the thumbnail's URL signatures as written (`signed.stored_signature`), for clients that build URLs from them; the API signs URLs itself |
| `md5_hash` | char(32), null | MD5 of the file's bytes: exact duplicates |
| `file_not_available` | bool | a stale flag kept from v2; the views count these photos |
| `hidden` | bool, indexed | hidden from everyone; the owner sees it only in show-hidden mode |
| `trashed_at` | datetime, null | when it was put in Trash; null: it isn't there. Its files and every row that points at it stay, so restoring sets it back to null and nothing else |
| `kind` | text choice | `photo` or `screenshot`: always its library's |
| `caption` | text, null | what owners and editors wrote, or found in the file (`captions.py`); shown to everyone who sees the photo. `''`: none; null: the file wasn't read for one yet. Never written to the file |

**Picture and thumbnail**

| Field | Type | Notes |
|---|---|---|
| `width`, `height` | int | as displayed (a photo turned by EXIF orientation 5–8 has them swapped) |
| `megapixels` | float | |
| `orientation` | small int, null | EXIF orientation 1–8 (photos only) |
| `thumbnail_width`, `thumbnail_height` | int | |
| `thumb_version` | positive int | bumped when a thumbnail is made again; the thumbnail URL carries it as `?v=`, so it can be cached forever (0: no `?v=`) |
| `colour` | char(7) | the thumbnail's average colour, `#rrggbb` |

**When and where**

| Field | Type | Notes |
|---|---|---|
| `date_taken` | datetime, null | the camera's wall clock, stored as if in the server's time zone ([ARCHITECTURE.md](../ARCHITECTURE.md#quirks-that-stay)) |
| `latitude`, `longitude`, `altitude` | float, null | a coordinate of exactly 0 is broken GPS (`BROKEN_GPS`), treated as no location |
| `location_city`, `location_admin1`, `location_country` | char, null | named by placewise from the coordinates (`place_names.py`): the city people would say, its state or province, the country |

**Video and camera**

| Field | Type | Notes |
|---|---|---|
| `video` | bool | |
| `duration_s`, `framerate`, `bitrate` | int, null | a video's |
| `mimetype` | char(32) | |
| `size_kb` | int | the file the app shows |
| `size_total_kb` | int | with its original, RAW and Live Photo clip |
| `camera_make`, `camera_model` | char(32) | |
| `exif` | JSON | every plain EXIF tag by name, as text; the camera details the API shows (exposure, f-number, ISO, shutter speed, aperture, flash, focal length) are read from it (`EXIF_FIELDS`) |
| `ai_index_info` | JSON | `objects` (stored object ids), `objects_model`, `blur_score`, `faces` (the face model id: looked at) |

**Screenshots only** (kept if it becomes a photo)

| Field | Type | Notes |
|---|---|---|
| `app` | char(64), indexed | the app it was taken in, from its name or given by hand |
| `device` | text choice | `''` (unknown), `phone`, `tablet`, `computer` |
| `monitors` | JSON, null | a capture of several monitors: `{"boxes": [[x, y, w, h], ...]` in 1/10000ths, `"shown": ...}` |

**Indexes**

| Index | For |
|---|---|
| `photo_date_taken_idx` (`date_taken`, `id`) | the timeline, newest first, keyset paging; date-range counts |
| `photo_kind_date_idx` (`kind`, `date_taken`, `id`) | the screenshot pages |
| `photo_lat_lng_idx` (`latitude`, `longitude`) | photos near a place (a bounding box) |
| `photo_orig_idx` (`library`, `orig_filepath`), `photo_raw_idx` (`library`, `raw_filepath`), only where set | whose original or RAW a file is (Superlatives and stats) |
| `photo_captioned_idx` (`library`, only rows with a caption) | search in captions |
| `photo_content_id_idx` (content_id, where not null) | the other file of a Live Photo |
| `photo_trashed_idx` (`trashed_at`), only where it's set | Trash and its daily clean-up |
| `idx_objects_gin` GIN on `ai_index_info` | object search (`ai_index_info @> '{"objects": [92]}'`); Postgres only, SQLite searches with `json_each` |

`Photo.save` copies the library's kind into a new row and cuts text read from files to fit its column. Background
jobs save only the fields they change (`save_fields`, `merge_ai_index_info`), so an edit made meanwhile (a
location, hiding) isn't undone.

## `Favourite`

A photo a person gave a heart: `user` and `photo` (both CASCADE), unique together (`photos_favourite_uniq`). Each
person has their own; shared albums and public links never show them. Lists get the flag in their own query
(`with_favourite` in `api_common.py`).

## `Album`, `AlbumPhoto`, `AlbumMember`

| Model | Field | Notes |
|---|---|---|
| `Album` | `id` | UUID |
| | `owner` | FK → User, CASCADE |
| | `name`, `description` | char(64); text, null |
| | `public` | anyone with the link sees it (`/api/v3/photos/public/albums/{id}`) |
| | `cover_photo` | FK → Photo, null, SET_NULL |
| | `created_at`, `updated_at` | |
| `AlbumPhoto` | `album`, `photo` | CASCADE both; unique (`album`, `photo`) |
| | `added_at`, `position` | |
| `AlbumMember` | `album`, `user`, `role`, `visible` | the SDK's `Member`; the owner has a row too; unique (`album`, `user`) |

## Faces and people

Faces found in photos and videos (`AI/faces.py`) and who they are, per account (`people.py`). Only kept in
libraries with `faces` on.

| Model | Field | Notes |
|---|---|---|
| `Face` | `photo` | FK → Photo, CASCADE. One row per face, shared by every account that can see the photo |
| | `frame` | a video's frame the face was found in; null for a photo |
| | `x`, `y`, `w`, `h` | the box in the upright photo or frame, in 1/10000ths of its width and height (so the thumbnail's too: face pictures are cut from it) |
| | `score` | the detector's confidence, in thousandths |
| | `model` | `AI/faces.json` `id`: which detector and recognizer |
| | `embedding` | binary: the recognizer's 512 numbers as a direction, int8 |
| | `quality` | sharpness of the aligned face (picks covers) |
| `FacePerson` | `owner` | FK → User, CASCADE. One account's person; never shared, nor through albums or links |
| | `contact_ref` | UUID, null: one of the owner's contacts, whose name wins while the `photos.contacts` integration is on (`receivers.py` clears or moves it) |
| | `name` | blank = unnamed |
| | `cover`, `cover_chosen` | FK → Face, SET_NULL; chosen by the account (kept) or the best face |
| | `hidden` | left off People (strangers); still gets their faces |
| | `centroid` | binary: the direction of the mean of its faces, int8 |
| | `not_same` | JSON list of ids of the account's people it isn't, kept on both |
| `FaceAssignment` | `user`, `face`, `person` | CASCADE; unique (`user`, `face`); `person` null for a hidden face |
| | `source` | `auto` (grouping), `confirmed`, `rejected` (never placed there again), `hidden` (nobody, never grouped) |

## `ScreenshotCandidate`

A photo that looks like a screenshot on a medium signal only: imported as a photo and listed for its owner to
decide. `photo` (one-to-one, the primary key, CASCADE), `reason`, `verdict` (null: undecided; `photo`: kept;
`screenshot`: moved), kept so a photo isn't asked about again.

## Materialized views

Both are made by `0002_views` (and again by `0008_trash`) from `apps/photos/sql/`: materialized views on PostgreSQL,
plain views on SQLite (the local test instance). Django doesn't manage them (`managed = False`).
Screenshots, hidden photos and Trash are left out of both; photos flagged `file_not_available` are counted.

**`PhotoLocationCache`** (`photos_photo_location_cache`): the photo heat map and place lists. One row per library,
rounded spot (5 decimals), year and "on a plane": `library_id`, `lat`, `lng`, `on_plane` (altitude at or above
2,000 m, `PLANE_ALTITUDE_M`: left out of heat maps and place lists), `dt_year`, `cnt`. Broken GPS (a coordinate of
exactly 0) is left out. Unique index on (`library_id`, `lat`, `lng`, `on_plane`, `dt_year`).

**`PhotoDaily`** (`photos_photo_daily`): timeline day headers, Stats and Storage. One row per library and day:
`id` (`"<library_id>-<day>"`), `library_id`, `day`, `photos`, `videos`, `size_kb`, `size_total_kb`, `length_s`
(video seconds). A day is `date_taken` in the server's time zone, starting at 5:00 (`DAY_OFFSET`, the default day
start in preferences); the zone is written into the view when the migration runs. Unique index on (`library_id`,
`day`).

**Refreshing.** `refresh_photo_matviews()` runs `REFRESH MATERIALIZED VIEW CONCURRENTLY` (plain `REFRESH` the first
time) and clears the cached photo stats. Ingest refreshes both views once at the end. Edits, hiding and deletes made
in the app go through `cache.schedule_matview_refresh`, which queues one Celery `refresh_photo_views` for a burst of
changes. Settings › Maintenance › Refresh photo caches does it by hand.

## Files on disk

| What | Where | URL |
|---|---|---|
| Library files | `<library path><filepath>`, under `[paths] photos` | `/photo_cdn/<signature>/<path>` (`url`) |
| a motion photo's clip | in the photo's file, never cut out to disk | `/photo_clip/<signature>/<path>?start=&size=` (`live_url`) |
| HEIF shown in a browser | made when asked for, never stored | `/photo_view/<signature>/<path>` (`view_url`) |
| Thumbnails | `<[paths] private>/photo_cache/thumbnail/<id>.webp`: at most 500 × 200 (screenshots larger), a video's from its first frame | `/private/<signature>/photo_cache/thumbnail/<id>.webp`, plus `?v=<thumb_version>` once remade (`thumb_url`) |

Paths are percent-encoded and the signature is the MD5 of everything after it as sent (query included) plus the
salt (`salt.txt`): what nginx's `secure_link_secret` checks (`apps/photos/signed.py`). nginx then serves the file
with `Cache-Control: public, max-age=31536000, immutable`; with `[photos] serve_files` (the local test instance)
Django does the same (`localfiles.py`).
