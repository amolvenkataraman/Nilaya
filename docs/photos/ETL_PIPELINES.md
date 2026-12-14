# Photos App — ETL Pipelines

The Photos app ingests photos and videos from a staging directory, extracts metadata, generates thumbnails, and optionally runs AI indexing (duplicates, blur score, object tags). All ingestion logic lives in `photos/indeximg.py`. AI indexing is in `photos/AI/`. Periodic execution is handled by Celery via `photos/tasks.py`.

---

## Overview

```
Filesystem (Ingest/)
        │
        ▼
photo_ingest_for_album()          [photos/indeximg.py]
        │
        ├── Date extraction (EXIF → filename → file mtime)
        ├── File organization (year/month dirs if split=True)
        ├── Photo record creation (Photo model)
        ├── EXIF metadata extraction (PIL + GPSPhoto)
        ├── Video metadata extraction (ExifTool + OpenCV)
        ├── place names from GPS (placewise service)
        ├── Thumbnail generation (PIL / OpenCV)
        ├── Hash computation (MD5)
        └── Materialized view refresh (PhotoLocationCache)

(Separate step, after an ingest that found new files: section 2)
ai_index_photos                    [photos/tasks.py, photos/AI/]
        ├── duplicates: md5         → Photo.md5_hash
        ├── quality: blur score     → ai_index_info.blur_score
        ├── objects: D-FINE (ONNX)  → ai_index_info.objects   (optional install)  ┐ one decode per photo, one read
        └── faces: YuNet + AuraFace → Face rows, people       (optional install)  ┘ per video frame (AI/pipeline.py)
```

---

## 1. Photo Ingest Pipeline — `photo_ingest_for_album()`

**File:** `photos/indeximg.py`  
**Signature:** `photo_ingest_for_album(album, user, refresh_matviews=True)`

### Trigger Points

- **Manual:** `POST /photos/ingest/` API endpoint
- **Automated:** Celery task `ingest_all_photos` (see section 3)

### Source Directory Convention

```
{album.location}/Ingest/**/*.*
```

Files matching these extensions are processed:
`jpg`, `jpeg`, `png`, `mp4`, `mpg`, `m4v`, `mov`, `mod`, `avi`, `3gp`, `mkv`, `gif`, `heic`, `heif`, `hif`

HEIF photos (`heic` from iPhones, `hif` from Sony and Canon cameras) are read through pi-heif (pillow-heif's decode-only build, without the GPL x265 encoder)
(`photos/imaging.py`): date, camera, GPS, thumbnail, blur score and object detection work as for JPEG. Browsers
other than Safari can't show HEIF, so the viewer, photo tools and shared albums load `view_url`, a JPEG made when
asked for at `/photo_view/<signature>/<path>` (signed like `/photo_cdn/`, never stored, cached by the browser);
`url` and downloads stay the original file.

---

### Step-by-Step Pipeline

#### Step 1 — Date Extraction (from source file)

Priority order:

| Priority | Method | Detail |
|----------|--------|--------|
| 1 | EXIF `DateTimeOriginal` | EXIF tag 36867 (then 306, 36868) via `photos.imaging.exif()`, any format incl. HEIF |
| 2 | Filename pattern | `VID_YYYYMMDD_HHMMSS` — strip `VID_`, parse first 15 chars |
| 3 | File modification time | `os.path.getmtime()` |
| 4 | File creation time | `os.path.getctime()` |

#### Step 2 — File Organization

```
If album.split == True:
    destination = {album.location}/{year}/{month}/{filename}
    filepath stored = "{year}/{month}/{filename}"
Else:
    destination = {album.location}/{filename}
    filepath stored = "{filename}"
```

Subdirectories are created with `os.makedirs()` if they don't exist.

#### Step 3 — Duplicate Detection

If the destination file already exists:
- **Skip** — do not overwrite
- **Auto-clean source:** if the file is older than 30 days, delete from Ingest/
- Continue to next file

#### Step 4 — File Copy & Record Creation

```python
shutil.copy2(source, destination)   # preserves metadata timestamps

p = Photo()
p.owner = user
p.album = album
p.filepath = relative_path
p.save()                            # gets UUID assigned
```

#### Step 5 — File Size

```python
p.size = os.path.getsize(filepath) / 1024           # KB
p.size_total = sum of main + orig + raw file sizes   # KB
```

#### Step 6a — Image Metadata Extraction (photos)

For non-video files, PIL is used to extract EXIF:

| Source | Field(s) Set |
|--------|-------------|
| `img.size` | `width`, `height` |
| `GPSPhoto.getGPSData()` | `latitude`, `longitude`, `altitude` |
| EXIF `Make` | `camera_make` |
| EXIF `Model` | `camera_model` |
| EXIF `ExposureTime` | `exposure` |
| EXIF `FNumber` | `fnumber` |
| EXIF `ISOSpeedRatings` | `isospeed` |
| EXIF `ShutterSpeedValue` | `shutterspeed` |
| EXIF `ApertureValue` | `aperture` |
| EXIF `Flash` | `flash` |
| EXIF `FocalLength` | `focallength` |
| EXIF `Orientation` | `orientation` |

Null bytes (`\x00`) in camera make/model strings are stripped.

#### Step 6b — Video Metadata Extraction

For video files (`mp4`, `mov`, `avi`, etc.):

```
p.video = True
p.update_info_exiftool()
```

`update_info_exiftool()` uses PyExifTool to read:

| ExifTool Tag | Field Set |
|-------------|-----------|
| `QuickTime:AndroidManufacturer` | `camera_make` |
| `QuickTime:AndroidModel` | `camera_model` |
| `File:MIMEType` | `mimetype` |
| `Composite:GPSLatitude` | `latitude` |
| `Composite:GPSLongitude` | `longitude` |
| `Composite:GPSAltitude` | `altitude` |
| `Composite:AvgBitrate` | `bitrate` |
| `Composite:Megapixels` | `megapixels` |

#### Step 7 — Date Re-Extraction (from destination file)

The date extraction logic runs a second time against the copied destination file to handle cases where the EXIF was only readable after the copy (or filename needed re-parsing from the final path).

```python
p.date_taken = dt
```

#### Step 8 — Reverse Geocoding

If `latitude` and `longitude` are set (and non-zero):

`p.refresh_city_data()` asks the placewise service (`apps/photos/place_names.py`, offline) for the photo's place
(`location_city`: the city, or the national park with the city it's in), state (`location_admin1`) and
country. When the service isn't running the photo keeps no names; Settings › Maintenance › Name photo
places fills them in later.

#### Step 9 — Thumbnail Generation

`p.gen_thumbnail()` dispatches based on file type:

**Images:**
```python
img = Image.open(filepath)
img = ImageOps.exif_transpose(img)   # correct orientation
img.thumbnail((500, 200))
img.save('/www/private/photo_cache/thumbnail/{id}.jpg')
```

**Videos** (`generate_video_thumbnail()`):
```python
cap = cv2.VideoCapture(filepath)
frame = first frame
# Apply rotation correction (90/180/270 degrees)
# Resize to 500×200
# Draw white play-button triangle overlay
# Draw duration label (MM:SS) in top-right corner
img.save(thumbnail_path)
```

After thumbnail is saved, dimensions and dominant color are extracted:
```python
thumb.resize((1, 1)).getpixel((0, 0))  # → dominant RGB
p.main_color = '#{r:02x}{g:02x}{b:02x}'
p.thumbnail_width, p.thumbnail_height = thumb.size
```

#### Step 10 — Hash Generation

```python
# photo_hash: stable token for photo file serving
hash_input = filepath_relative + SALT
p.photo_hash = md5(hash_input)

# thumbnail_hash: stable token for thumbnail serving
thumb_input = f"photo_cache/thumbnail/{id}.jpg{SALT}"
p.thumbnail_hash = md5(thumb_input)
```

The salt is loaded from `/Comptech/salt.txt` at startup.

#### Step 11 — Materialized View Refresh

After all files in the album are processed:
```python
if refresh_matviews:
    refresh_photo_location_cache()
    # → REFRESH MATERIALIZED VIEW photos_photo_location_cache;
```

---

## 2. AI indexing — `photos/AI/` and `ai_index_photos`

After an ingest that found new files, `ingest_all_photos` queues `ai_index_photos(photo_ids)` (when
`PHOTOS_AI_INDEX_ON_INGEST` is on, the default), in the `ai` queue, which one worker process serves (`Comptech.sh`
window 5: the models take ~1.2 GB). It runs four steps, **each on its own**: a step that fails (a
missing library or model, a bug, an unreadable file) is logged with its traceback and the others still run. The
cheap ones go first:

| Step | Module | Stores | Needs |
|---|---|---|---|
| duplicates | `photos/AI/duplicates.py` | `Photo.md5_hash` | nothing extra |
| quality | `photos/AI/quality.py` | `ai_index_info["blur_score"]` (Laplacian variance; images only) | OpenCV (base install) |
| objects | `photos/AI/objects.py` | `ai_index_info["objects"]` (+ `"objects_model"`) | **the optional AI install** and the model file |
| faces | `photos/AI/faces.py` | `Face` rows, `ai_index_info["faces"]` (the model id: done) | the AI install and the two face model files; only in libraries with face scanning on (`Album.faces`, default on) |

objects and faces look at the picture: `photos/AI/pipeline.py` runs them photo by photo and decodes each photo
once, at the larger size either wants (faces: both sides >= 1024, so ~2000 px for a 12 MP JPEG). For a video it
reads frames sampled across it, spaced by its length (`photos/AI/pipeline.json`: under 15 s every 0.5 s, under
5 min every 2 s, under 30 min every 10 s, else every 30 s; at most 60), one at a time, each read once for both.

`python manage.py index_photos [--feature=duplicates|quality|objects|faces] [--force] [--sleep=0.1]` runs the same
steps over the whole library (resumable: done photos are skipped unless `--force`).

### Faces (Photos › Browse › People)

YuNet 2023mar (OpenCV Zoo, MIT, 230 KB, through OpenCV's `FaceDetectorYN`) finds faces at 640 px, and again at
1280 px on photos where it found anything; faces scoring >= 0.8, >= 40 px wide in the decoded picture and sharp
enough (Laplacian variance >= 30 of the aligned face) are kept. Each is aligned on five landmarks (112 x 112) and
embedded by AuraFace v1 (`glintr100.onnx` from fal/AuraFace-v1, Apache-2.0, 261 MB, ONNX Runtime): 512 numbers,
stored as its direction in int8 (0.5 KB a face). Only that file of the AuraFace repo is used: its other files are
InsightFace's (non-commercial). Thresholds and model pins are data: `photos/AI/faces.json`.

Faces are looked for whenever the face models are installed, in every library with face scanning on (`Album.faces`,
on by default; its owners and editors switch it in Photos › Browse › People, `PATCH /api/v2/photos/libraries/{id}`; off
deletes its faces and done markers). They're found after each ingest (`ai_index_photos`), nightly for anything not
looked at yet (`find_faces`: a library switched on, models newly installed) and at once when a library is switched
on. Each account's faces are grouped into its own people (`photos/people.py`): new faces join the nearest person
centroid at cosine >= 0.5; the rest are clustered (mutual 10-nearest neighbours at cosine >= 0.4, connected
components, numpy only) and groups of 3+ become people; an account given a library has its faces grouped
(`group_faces`). People whose centroids are alike at cosine >= 0.6 (`same_person`) are offered as *Same person?*
pairs to merge, or tell apart for good (`Person.not_same`). People, names, assignments and hidden faces (`Person`, `FaceAssignment`) are per account and never
shared; `Face` rows are shared. Face pictures are cut by the browser from the thumbnail, or for a video face from
the frame it was found in (`GET /api/v2/photos/faces/{id}/picture`, read from the video when asked for). In a
video, a face overlapping one in the frame before is taken to be the same person and not embedded again, and of
faces alike (cosine >= 0.5) only the biggest is kept: one face per person per video. `python manage.py fetch_object_model --faces` fetches and checks the two files (`PHOTOS_FACE_MODELS`).
Looking at a photo again (`--force`, or a new model id in faces.json) updates its faces in place: a face found where
one was (boxes overlapping by IoU >= 0.5) keeps its id, so confirmed and rejected faces stay so; only faces that
appeared or vanished are added or deleted, and the people's centroids are worked out anew.

### Object detection

**Model:** D-FINE-N trained on COCO (`dfine_n_coco.onnx`, 15 MB), 80 classes, run with ONNX Runtime on the CPU.
Code and weights Apache-2.0 ([ustc-community/dfine-nano-coco](https://huggingface.co/ustc-community/dfine-nano-coco),
ONNX export [onnx-community/dfine-nano-coco-ONNX](https://huggingface.co/onnx-community/dfine-nano-coco-ONNX)),
trained on COCO only (annotations CC BY 4.0; no Objects365, whose terms are academic-only); ONNX Runtime is MIT.
No PyTorch. It replaced ultralytics' YOLO11n trained on Objects365 (AGPL-3.0) in December 2026:
[OBJECT_DETECTION_COMPARISON.md](OBJECT_DETECTION_COMPARISON.md) measures the change and lists the labels lost.

**The model and its labels are data:** `photos/AI/objects.json` holds the model (file, pinned URL, sha256), the
confidence threshold (0.5), one entry per model label (the id stored, the names search and Browse use), and the
extra search words (`synonyms`, `groups`). Changing the model means changing that file (and running
`fetch_object_model`); a model file whose class count doesn't match the label list is refused with one log line.

```
1. Decode the photo upright (EXIF orientation), RGB; JPEGs decoded at 1/2-1/8 scale (at least 640 px)
   — HEIF through pi-heif; videos: up to 60 frames through OpenCV (photos/AI/pipeline.py, shared with faces)
2. Squash to 640x640 (bilinear), scale to 0..1                        [photos/AI/dfine.py, numpy + Pillow]
3. ONNX Runtime: 300 queries -> logits (300, 80), boxes (300, 4)
4. Sigmoid scores, best 300 (query, class) pairs, keep score >= threshold
5. Label 0..79 -> stored id through objects.json "labels" (person 0, car 5, dog 92, toothbrush 226, ...)
6. photo.merge_ai_index_info(objects=[ids], objects_model="dfine_n_coco")   # the model file's name
```

Stored ids are Objects365 class indexes, as the earlier models stored them: each COCO class is stored as the id of
the same thing there, with the name it had (COCO "tv" is id 37, "Monitor / Tv"; "bird" is 56, "Wild Bird";
"suitcase" is 120, "Luggage"), so photos tagged before the switch keep being found for those 80. Ids the current
labels don't have (street lights, glasses, hats... from the old model) stay stored but are not named: photo
details, Browse and search skip them until `index_photos --feature=objects --force` re-tags the library (about
0.17 s a photo per core). Boxes and scores are not stored.

**Cost:** about 0.17 s of one CPU core per photo (a bit less than the old model), ~220 MB of RAM in the process
that runs it, 15 MB on disk plus ONNX Runtime (~17 MB wheel). A video frame costs about 0.5 s (full-size frame
decode included), so a 60-frame video ~30 s.

### Optional AI install

The base install (`requirements.txt`) has no ML runtime. Object tags need:

```bash
pip install -r requirements.txt -r requirements-ai.txt   # adds onnxruntime (MIT)
python manage.py fetch_object_model                      # downloads the model once (ONLINE_MODE only) and checks it
```

`fetch_object_model` downloads from a URL pinned to one Hugging Face revision and refuses a file whose sha256 is not
the one in `photos/AI/objects.json` (`f7febe9695cd6f71120abbeb0642d3d6b6c6bcc36f0ba1d79b66d302b5860814`). With `ONLINE_MODE` off it downloads nothing and
prints the `curl` and `sha256sum -c` commands to copy the file in by hand; `--check` only verifies the file that is
there. Nothing at run time downloads anything: a missing file is reported, never fetched.

Without onnxruntime or the file, the objects step logs **one line** (`Object detection skipped: ...`) and returns:
photos get no object tags, object search finds nothing new, and duplicates, blur scores and everything else work.

| Setting | Default | |
|---|---|---|
| `PHOTOS_AI_INDEX_ON_INGEST` | `True` (`False` in `settings_local`) | run the AI steps after each ingest |
| `PHOTOS_OBJECTS_MODEL` | `BASE_DIR / "models" / "dfine_n_coco.onnx"` | the model file; `""` switches object detection off. Another D-FINE COCO export (e.g. `dfine_s_coco`) works too: same 80 labels |
| `PHOTOS_AI_THREADS` | `1` | ONNX Runtime threads per worker process |
| `PHOTOS_FACE_MODELS` | `BASE_DIR / "models"` | the folder with the two face model files; `""` switches faces off for everyone |

### Querying AI-Indexed Photos

`ai_index_info["objects"]` is a list of ids. On Postgres the GIN index on `ai_index_info` serves containment
queries; SQLite uses `json_each` (`photos/browse.py`, `photos/search.py` `objects_q`):

```python
Photo.objects.filter(ai_index_info__contains={"objects": [92]})   # dog
```

```sql
SELECT * FROM photos_photo WHERE ai_index_info @> '{"objects": [92]}';
```

---

## 3. Celery Task — `ingest_all_photos()`

**File:** `photos/tasks.py`  
**Decorator:** `@shared_task`

```python
@shared_task
def ingest_all_photos(user_id=None):
    if user_id:
        albums = Album.objects.filter(owner_id=user_id)
    else:
        albums = Album.objects.all()

    for album in albums:
        photo_ingest_for_album(album, album.owner, refresh_matviews=False)

    refresh_photo_location_cache()   # single refresh after all albums
```

- Passing `user_id` scopes ingestion to one user's albums
- Materialized view is refreshed once at the end rather than per-album
- With `PHOTOS_AI_INDEX_ON_INGEST`, the new photos are queued for `ai_index_photos` (section 2)

### Celery worker concurrency

`Comptech.sh` starts the worker with `--concurrency` = the CPU cores less one (left for Daphne and Postgres), at
least 1 and at most 4: 2 cores → 1, a 4-core Pi → 3, 8 or more → 4. Set `CELERY_CONCURRENCY` in the environment
of `Comptech.sh` to choose (`CELERY_CONCURRENCY=2 ./Comptech.sh`). AI indexing (`ai_index_photos`, `find_faces`,
`group_faces`) is routed to the `ai` queue (`CELERY_TASK_ROUTES`), served by a separate worker with
concurrency 1 (window 5), so the models (~200 MB objects, ~1 GB faces) are loaded once, with `PHOTOS_AI_THREADS`
threads.

---

## 4. One-off maintenance

The old one-off scripts in `scripts/` (bulk EXIF dates, thumbnails, GPX geotagging, reverse geocoding,
clock offsets) were removed. Use the management commands instead: `index_photos` (AI indexing),
`fix_orientation` (thumbnails), and the Locate tool in Photos for missing locations.

---

## File Lifecycle

```
{album.location}/Ingest/subdir/photo.jpg   ← source (user drops files here)
        │
        │  [ingest pipeline]
        ▼
{album.location}/{year}/{month}/photo.jpg  ← permanent storage (if split=True)

/www/private/photo_cache/thumbnail/{uuid}.jpg  ← generated thumbnail

[source file deleted from Ingest/ after 30+ days if already processed]
```

### File Deletion

`delete_photo(p)` in `photos/models.py`:
1. Remove `/www/private/photo_cache/thumbnail/{id}.jpg`
2. Remove `{album.location}/{filepath}`
3. Remove `orig_filepath` and `raw_filepath` if they exist
4. `p.delete()` — removes the database record

---

## Error Handling

| Layer | Strategy |
|-------|----------|
| Date extraction | Cascading fallbacks (EXIF → filename → mtime → ctime) |
| EXIF field extraction | Individual `try/except KeyError` for each field; missing fields silently skipped |
| GPS extraction | `try/except`; photo saved without location data |
| Thumbnail generation | `try/except (FileNotFoundError, UnidentifiedImageError, OSError)`; error printed, photo saved without thumbnail |
| ExifTool errors | `ExifToolExecuteError` caught; returns early without updating |
| Reverse geocoding | Bare `except`; photo saved without city/country |
| Video capture | `FileNotFoundError` raised if OpenCV cannot open file |
| AI indexing | Each step (duplicates, quality, objects, faces) in its own `try`: a failure is logged with its traceback and the next step runs; inside a step, a photo that fails is printed and skipped |
| Object detection unavailable | No onnxruntime, no model file or `PHOTOS_OBJECTS_MODEL = ""`: one log line, the step returns, no tags written |
