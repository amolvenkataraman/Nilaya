# Photos ingest and AI indexing

How files dropped in a library's Ingest folder, named by path or uploaded from the web app become photos, and how photos then get object tags, blur scores,
file hashes and faces. Paths are under `server/apps/photos/`. The models and views are in
[DATA_MODEL.md](DATA_MODEL.md).

```mermaid
flowchart TD
    I["Ingest folder<br/>(Syncthing, cards, other phones)"] --> T["ingest_all_photos<br/>(tasks.py)"]
    T -->|each library| L["photo_ingest_for_library<br/>(indeximg.py: walks Ingest)"]
    U["web upload<br/>(webupload.py)"] -->|"into Ingest/Uploads, then a move"| B
    C["manage.py ingest_file"] --> B
    L --> B["ingest_batch, under the library's lock<br/>(ingest.py)"]
    B --> F["import_file: date, folder, name,<br/>copy or link, Photo row, details, thumbnail"]
    B --> R["import_raw: next to their photo"]
    B --> S["screenshots: to the screenshot library<br/>(screenshots/ingest.py)"]
    T --> V["refresh both views"]
    T -->|new photos| D["index_files (main queue):<br/>duplicates, quality"]
    T -->|new photos, index_on_ingest| A["ai_index_photos<br/>(the ai queue)"]
    A --> P["AI/pipeline.py: objects, faces"]
```

## 1. Ingest

### When it runs

There's no schedule: files arrive whenever, and an ingest runs when someone asks.

- **Photos › Ingest**: `POST /api/v3/photos/ingest` (owners and editors) queues `ingest_all_photos(user_id)` for
  every library, of either kind, the person owns or edits.
- **Settings › Maintenance › Ingest new files**: every library, as each owner.
- **`manage.py ingest`**, from the shell: every library, or `--library ID` (repeatable), each as its owner.
  `--move` is for bringing in photos you already have, once: put the folder in a library's Ingest folder and run
  `manage.py ingest --library ID --move`. Each file imported then leaves Ingest instead of staying as a second copy
  (on the same disk the library file is a hard link to it, so no extra space and nothing rewritten; across disks a
  copy, compared byte for byte before the Ingest file goes). Only a file whose library copy is proven identical
  leaves; one already in the library, unreadable, a RAW with no photo and no preview inside, or one whose import failed stays.
- **`manage.py ingest_file --library ID <files>`**: particular files anywhere on the server, without an Ingest
  folder. They're only read (copied in, never moved or deleted, even one the library holds already) unless `--move`
  is given; then each leaves once the library holds the same bytes. The files become the library's owner's
  (`--user` for one of its editors). A photo and its RAW given together pair up.
- **Uploads from the web app** (drag files onto Photos): `POST /api/v3/photos/libraries/{id}/upload?name=…&modified=…`
  with the file as the raw body, one file per request, into a library the person owns or edits. See "Uploads" below.
- **`manage.py seed_local --photos`**, on the local test instance.

Every way in goes through `ingest.py` (`ingest_batch`, `ingest_paths`): `indeximg.py` only walks Ingest folders
and deletes photos with their files. How the source file is treated is the run's (`ingest.Run`): copied or moved
(`move`), and when the library holds it already, kept for the keep-days (an Ingest folder), deleted at once (an
upload) or left alone (a file named by path).

`ingest_all_photos` ingests each library (`photo_ingest_for_library`), refreshes both materialized views once at the
end, then for the new photos (not screenshots) queues `index_files` (md5 and blur score: cheap, on the main queue,
always) and `ai_index_photos` (object tags and faces, on the `ai` queue) when `[photos] index_on_ingest` is on, and
tells each person what arrived ("Ingest finished: 12 new photos", or "nothing new").

### Which files

Everything in `<library path>Ingest/`, at any depth (`ingest_files`), except:

- hidden files and folders (`.name`);
- symlinks, to files or folders: never followed, so a link put there by a sync app can't make ingest read, copy or
  delete anything outside (Ingest itself may be a link);
- names with a line break (they would pass options to exiftool).

| Kind | Extensions (`photofile.py`) |
|---|---|
| Photos | `jpg`, `jpeg`, `png`, `gif`, `heic`, `heif`, `hif`, `webp`, `avif`, `tif`, `tiff` |
| Videos | `mp4`, `mpg`, `m4v`, `mov`, `mod`, `avi`, `3gp`, `mkv` |
| RAW | `dng`, `cr2`, `cr3`, `nef`, `arw`, `srw`, `orf`, `rw2`, `raf`, `pef`, `3fr`, `erf`, `mef`, `mos`, `crw`, `kdc`, `sr2`, `x3f`, `mrw` |

Photos and videos go first, then RAW files, so a RAW finds the photo it belongs to.

### One file (`import_file`)

1. **When it was taken** (`_extract_date_taken`), as the camera's wall clock: Pillow's EXIF for photos (tags 36867
   DateTimeOriginal, 306, 36868; HEIF too); then exiftool (`EXIFTOOL_DATES`: QuickTime and Sony XML dates for
   videos, EXIF and XMP dates for RAWs and photos without); then its name (`_name_date`): a
   `YYYYMMDD_HHMMSS`, WhatsApp's `IMG-20240622-WA0012` (a day only: from noon, in their order), or a date as
   screenshots, Signal and Telegram write it; then the file's modification time. A date with an offset keeps its
   wall time; a UTC one (QuickTime's own, a Pixel's `PXL_` name) is turned into the clock time of the place the
   file names (`zone_near`), or the server's when it names none. Videos imported before that:
   `manage.py fix_video_times`.
2. **Folder:** `<year>/<month>/` when the library is `split`, else the top.
3. **Name** (`library_slot`): the first free name in that folder: `IMG_1234.JPG`, then `IMG_1234_2.JPG` and so on.
   When a file of that name holds the same bytes (compared byte for byte, never by hash), the file is already in the
   library: nothing is imported, and the Ingest copy is deleted once it has been in Ingest for the library's days
   for its kind (`keep_days`): the library's own (Photos › Libraries, the clock button; owners), else the server's,
   `[photos] keep_photos_days` (90), `keep_videos_days` (30) and `keep_raw_days` (30). Counted from when the file
   arrived, not when it was taken. When the file of that name can't be read (disk offline), the Ingest file is left
   alone. A photo in Trash still holds its name: a copy that was in Ingest all along leaves it there, and one added
   since (uploaded, named by hand, or arrived in Ingest after the photo was deleted) restores it (`added_again`).
4. **Copy** (`place`): from a descriptor opened without following links, keeping the file's times and mode. The
   local test instance hardlinks instead (`[photos] ingest_hardlink`).
5. **Row:** a `Photo` with its owner (who ran the ingest), library, `filepath`, `video`, `date_taken` and `caption`.
   If the row can't be saved, the copied file is removed again, so it can't pass for imported next time. The caption
   (`captions.py`) comes from an `.xmp` sidecar beside the file in Ingest (`IMG.JPG.xmp` or `IMG.xmp`; it stays
   there), else for photos from the file: XMP dc:description, IPTC Caption-Abstract, EXIF ImageDescription. What
   cameras write there by themselves ("OLYMPUS DIGITAL CAMERA") is skipped. Star ratings aren't read.
6. **Details**, each step on its own (one that fails is logged, and the photo is kept without it):
   - `update_all_metadata`: sizes (`size_kb`, `size_total_kb`); for a photo, through Pillow: width and height (as
     displayed), orientation, camera make and model, every plain EXIF tag (`exif`), and GPS (Pillow,
     every format); for a video, through exiftool: make and model (Android's tags), MIME type, megapixels, bitrate and
     GPS; then the place names from placewise (`place_names.py`; left empty when the service isn't running:
     Settings › Maintenance › Name photo places fills them later) and the file's MD5.
   - `gen_thumbnail`: a WebP at most 500 × 200 (screenshots get a bigger box), from the upright picture (JPEGs
     decoded straight at a reduced scale); for a video, its first frame through OpenCV, which also gives the
     video's size, length and frame rate. Then the thumbnail's size and average colour.
   - `regen_hashes`: `photo_hash` and `thumbnail_hash`.

HEIF photos are read through pi-heif (pillow-heif's decode-only build, without the GPL x265 encoder; `imaging.py`),
so dates, GPS, thumbnails, blur scores and object detection work as for JPEG. Browsers other than Safari can't show
HEIF, so the app loads `view_url`, a JPEG made when asked for at `/photo_view/<signature>/<path>`; `url` and
downloads stay the original.

### RAW files (`_ingest_raw`)

A RAW file goes next to the photo it belongs to: same base name (ignoring `(1)` and `_2` style suffixes) or the same
`YYYYMMDD_HHMMSS`, the nearest in time if several match. It's placed in that photo's folder and recorded as its
`raw_filepath`, and the photo's `size_total_kb` grows. One whose photo is in Trash stays in Ingest. A RAW that matches
no photo becomes a photo itself, shown by the JPEG its camera put inside it (`imaging.raw_preview`, exiftool). When its
photo turns up later (same name, taken within two seconds), the same row takes that file as its picture and keeps the
RAW next to it, so albums, place and everything else stay (unless the RAW is in Trash: then that file is a photo of its
own). A RAW with no preview of at least 600 px stays in Ingest: it may be the only copy of that picture.

### Files that can't be opened (`broken.py`)

Each new file is looked at before it is placed. One that is empty, isn't a photo or video whatever its name says, or is
cut off with less than a quarter of the picture there stays in Ingest, and is never deleted. Its reason, in plain
words, goes in `Library.refused`, which every ingest of the folder writes anew (so a file whose copy finishes comes in
next time): Photos › Libraries lists them for the library's owners and editors, the ingest notification counts the new
ones, and an upload answers with it at once. A cut-off photo that shows more than that comes in, with a thumbnail of
what is there. An error of the disk isn't the file's fault and isn't listed.

### Live Photos and motion photos (`live.py`)

An iPhone's Live Photo is a still and a clip of about three seconds, with the same identifier in both (Apple's
MakerNotes in the still, the QuickTime key `com.apple.quicktime.content.identifier` in the `.MOV`). They are one
photo: the clip is its `live_filepath`, counted in `size_total_kb`, and never an item of its own.

- **The photo first**: the clip goes next to it when it arrives, however much later. **The clip first**: it comes in as
  a video, and becomes the photo's clip when the photo arrives (its file stays where it is; its places in albums,
  hearts and caption go to the photo, which is hidden if the clip was).
- An edited photo and its clip (`IMG_E7001`) can carry the original's identifier, so edited files only pair with edited
  ones. A clip whose photo has another clip already is an ordinary video.
- A **motion photo** (Google, Samsung) is one file with an MP4 at its end. Its place comes from the XMP
  (`MotionPhoto`'s directory, or the older `MicroVideoOffset`), Samsung's trailer, or HEIF's `mpvd` box, and counts
  only if an MP4 really starts there. Nothing is cut out to disk: `/photo_clip/` sends those bytes of the photo.
- Deleting, hiding and moving a photo between libraries take its clip along. Albums shared by a link show the photo
  without its clip.

`manage.py join_live_photos` (Settings › Maintenance) joins the pairs of libraries from before this.

### Screenshots (`screenshots/`)

- A **screenshot library**'s Ingest is ingested the same way, but each file is dated by its name first: desktop
  screenshots carry no EXIF, and a copy loses the modification time.
- A **photo library with `screenshots_to`** sorts its files (`screenshots/detect.py`, patterns and sizes in
  `signals.json`): a strong signal (a screenshot folder or name, Android EXIF without a camera) sends the file to the
  screenshot library, under that library's lock; a medium one (a PNG the size of a known screen) imports it as a
  photo and puts it on the review list (`ScreenshotCandidate`). Without `screenshots_to` nothing is checked.

### Locks and failures

One ingest per library at a time: `ingest_lock` (a cache lock, 30 minutes, extended after each file). Anything else
that places or moves files in a library takes it too (screenshot routing, moves between photos and screenshots). A
second ingest of a busy library skips it, leaving its new files to the one running. One bad file is logged and the others carry on.

### Deleting photos

Deleting a photo or screenshot puts it in Trash (`trash.py`): `Photo.trashed_at` is set, and it's gone from every
page. The library's owners and editors can restore it from Photos › Trash, or delete it for good, for `[photos]
keep_trash_days` (30). Then the daily `empty_old_trash` (beat `photos-trash`, 04:15) deletes it for good. One whose
library folder is missing or empty (a disk that isn't mounted) waits in Trash. A signed file link copied earlier
works while the photo is in Trash, as it does for a hidden one.

Deleting for good is `delete_photos` (`indeximg.py`): it removes the library file, the thumbnail, the original, RAW and
Live Photo clip (and their rows, if they have their own), and copies with the same bytes still in the library's Ingest
folder, or the next ingest would bring them back (but not one that arrived after the photo went to Trash: it was added
again); then the row.

## 2. AI indexing

After an ingest that found new photos, `ai_index_photos(photo_ids)` runs in the `ai` Celery queue, which one worker
process serves (`deploy/nilaya.sh` window 5), so the models are loaded once. Its steps run **each on its own**: one
that fails (a missing package or model, a bug, an unreadable file) is logged with its traceback and the others still
run. The cheap ones go first.

| Step | Module | Stores | Needs |
|---|---|---|---|
| duplicates | `AI/duplicates.py` | `Photo.md5_hash` (already set at ingest; this fills older photos) | nothing extra |
| quality | `AI/quality.py` | `ai_index_info["blur_score"]` (Laplacian variance; images only) | OpenCV (base install) |
| objects | `AI/objects.py` | `ai_index_info["objects"]`, `["objects_model"]` | the optional AI install and the model file |
| faces | `AI/faces.py` | `Face` rows; `ai_index_info["faces"]` (the face model id: looked at) | the AI install and the two face model files; only in libraries with `faces` on |

objects and faces look at the picture: `AI/pipeline.py` runs them photo by photo and decodes each photo once, at the
larger size either wants (faces: both sides at least 1024 px). For a video it reads frames sampled across it,
spaced by its length (`AI/pipeline.json`: under 15 s every 0.5 s, under 5 min every 2 s, under 30 min every 10 s,
else every 30 s; at most 60), one at a time, each read once for both.

`python manage.py index_photos [--feature=all|duplicates|quality|objects|faces] [--force] [--sleep=0.1]` runs the
same steps over the whole library. It's resumable: photos already done are skipped unless `--force`.

### Object detection

**Model:** D-FINE-N trained on COCO (`dfine_n_coco.onnx`, 15 MB), 80 classes, on ONNX Runtime on the CPU. Code and
weights Apache-2.0 ([ustc-community/dfine-nano-coco](https://huggingface.co/ustc-community/dfine-nano-coco), ONNX
export [onnx-community/dfine-nano-coco-ONNX](https://huggingface.co/onnx-community/dfine-nano-coco-ONNX)), trained
on COCO only (annotations CC BY 4.0; no Objects365, whose terms are academic-only); ONNX Runtime is MIT. No PyTorch.
It replaced ultralytics' YOLO11n trained on Objects365 (AGPL-3.0) in December 2026:
[OBJECT_DETECTION_COMPARISON.md](OBJECT_DETECTION_COMPARISON.md) measures the change and lists the labels lost.

**The model and its labels are data:** `AI/objects.json` holds the model (file, pinned URL, sha256), the confidence
threshold (0.5), one entry per model label (the id stored, the names search and Browse use), and extra search words
(`synonyms`, `groups`). Changing the model means changing that file and running `fetch_object_model`; a model file
whose class count doesn't match the labels is refused with one log line.

```
1. Decode the photo upright (EXIF orientation), RGB; JPEGs decoded at 1/2-1/8 scale (at least 640 px)
   — HEIF through pi-heif; videos: up to 60 frames through OpenCV (AI/pipeline.py, shared with faces)
2. Squash to 640x640 (bilinear), scale to 0..1                        [AI/dfine.py, numpy + Pillow]
3. ONNX Runtime: 300 queries -> logits (300, 80), boxes (300, 4)
4. Sigmoid scores, best 300 (query, class) pairs, keep score >= threshold
5. Label 0..79 -> stored id through objects.json "labels" (person 0, car 5, dog 92, toothbrush 226, ...)
6. photo.merge_ai_index_info(objects=[ids], objects_model="dfine_n_coco")   # the model file's name
```

Stored ids are Objects365 class indexes, as the earlier models stored them: each COCO class is stored as the id of
the same thing there, with the name it had (COCO "tv" is 37, "Monitor / Tv"; "bird" is 56, "Wild Bird"; "suitcase"
is 120, "Luggage"), so photos tagged before the switch are still found for those 80. Ids the current labels don't
have (street lights, glasses, hats... from the old model) stay stored but aren't named: photo details, Browse and
search skip them until `index_photos --feature=objects --force` tags the library again. Boxes and scores aren't
stored.

**Cost:** about 0.17 s of one CPU core per photo, ~220 MB of RAM in the process that runs it, 15 MB on disk plus
ONNX Runtime (~17 MB wheel). A video frame costs about 0.5 s (full-size frame decode included), so a 60-frame video
about 30 s.

**Querying:** `ai_index_info["objects"]` is a list of ids. On Postgres the GIN index on `ai_index_info` serves
containment queries; SQLite uses `json_each` (`browse.py`, `search.py` `objects_q`):

```python
Photo.objects.filter(ai_index_info__contains={"objects": [92]})   # dog
```

### Faces (Photos › People)

YuNet 2023mar (OpenCV Zoo, MIT, 230 KB, through OpenCV's `FaceDetectorYN`) finds faces at 640 px, and again at
1280 px on photos where it found anything scoring 0.5 or more. Faces scoring at least 0.8, at least 80 px wide in
the decoded picture and sharp enough (Laplacian variance of the aligned face at least 30) are kept. Each is aligned
on five landmarks (112 × 112) and embedded by AuraFace v1 (`glintr100.onnx` from fal/AuraFace-v1, Apache-2.0,
261 MB, ONNX Runtime): 512 numbers, stored as their direction in int8 (0.5 KB a face). Only that file of the AuraFace
repo is used: its other files are InsightFace's (non-commercial). Thresholds and model pins are data:
`AI/faces.json` (the numbers here are its current values).

- **When.** Faces are looked for whenever the face models are installed, in every library with `faces` on (its
  owners and editors switch it in Photos › People, `PATCH /api/v3/photos/libraries/{id}`; off deletes its faces and
  done markers): after each ingest (`ai_index_photos`), nightly for anything not looked at yet (`find_faces`, beat
  `photos-faces` at 03:30: a library switched on, models newly installed), and at once when a library is switched
  on.
- **People.** Each account's faces are grouped into its own people (`people.py`): a new face joins the nearest
  person whose centroid is at cosine 0.55 or more (`assign_similarity`); the rest are clustered (mutual 10-nearest
  neighbours at cosine 0.5 or more, connected components, numpy only), and groups of 3 or more become people. An
  account given a library has its faces grouped (`group_faces`). People whose centroids are alike at cosine 0.6 or
  more (`same_person`) are offered as *Same person?* pairs, to merge or to tell apart for good
  (`FacePerson.not_same`).
- **Per account.** People, names, assignments and hidden faces (`FacePerson`, `FaceAssignment`) are per account and
  never shared; `Face` rows are shared.
- **Pictures.** A photo's face picture is cut by the browser from the thumbnail; a video face's from the frame it
  was found in (`GET /api/v3/photos/faces/{id}/picture`, read from the video when asked for).
- **Videos.** A face overlapping one in the frame before is taken to be the same and not embedded again, and of faces
  alike at cosine 0.5 or more only the biggest is kept: one face per person per video.
- **Looking again** (`--force`, or a new model id in `faces.json`) updates faces in place: a face found where one was
  (boxes overlapping by IoU 0.5 or more) keeps its id, so confirmed and rejected faces stay so; only faces that
  appeared or vanished are added or deleted, and the centroids are worked out anew.

### The optional AI install

The base install (`server/requirements.txt`) has no ML runtime. Object tags and faces need, from `server/`:

```bash
pip install -r requirements.txt -r requirements-ai.txt   # adds onnxruntime (MIT)
python manage.py fetch_object_model                      # the object model, once, checked against its sha256
python manage.py fetch_object_model --faces              # the two face models
```

`fetch_object_model` downloads from URLs pinned to one Hugging Face revision and refuses a file whose sha256 isn't
the one in `objects.json` or `faces.json`. With `[site] online = false` it downloads nothing and prints the URLs and
checksums to copy the files in by hand; `--check` only verifies the files that are there. Nothing at run time
downloads anything: a missing file is reported, never fetched.

Without onnxruntime or a model file, the step logs **one line** and returns: photos get no object tags or faces, and
duplicates, blur scores and everything else work.

| `nilaya.toml` | Setting | Default | |
|---|---|---|---|
| `[photos] index_on_ingest` | `PHOTOS_AI_INDEX_ON_INGEST` | `true` (`false` on the local test instance) | queue object tags and faces after each ingest (duplicates and blur scores always run, on the main worker) |
| `[photos] objects_model` | `PHOTOS_OBJECTS_MODEL` | `<[paths] models>/dfine_n_coco.onnx` | the model file; `""` switches object detection off. Another D-FINE COCO export (e.g. `dfine_s_coco`) works too: same 80 labels |
| `[photos] face_models` | `PHOTOS_FACE_MODELS` | `[paths] models` | the folder with the two face model files; `""` switches faces off for everyone |
| `[photos] ai_threads` | `PHOTOS_AI_THREADS` | `1` | ONNX Runtime threads per model |

## 3. Workers

`deploy/nilaya.sh` starts the main Celery worker (window 2, queue `nilaya`) with one process at rest and, while tasks are
waiting (`nilaya/autoscale.py`), at most the CPU cores less one (left for Daphne and Postgres), at least 1 and at most 4: 2 cores → 1, a 4-core Pi → 3, 8 or more → 4.
Set `CELERY_CONCURRENCY` in its environment to choose. AI indexing (`ai_index_photos`, `find_faces`, `group_faces`)
is routed to the `ai` queue (`CELERY_TASK_ROUTES`), served by its own worker (window 5) with one process while there's
work and none at rest: the models take ~200 MB for objects and ~1 GB for faces. Without a model file the main worker
takes that queue and window 5 isn't started, so run `deploy/nilaya.sh` again after installing models.

## 4. Maintenance

Settings › Maintenance runs Photos' jobs (`maintenance.py`): name photo places, read captions from files (each photo
once, so it can be stopped and run again), refresh photo caches, ingest new files, join Live Photos with their clips,
fix photo orientation, find duplicate files (MD5 for photos without one), find screenshots in photo
libraries, score blur. The management commands, from `server/`:

| Command | What |
|---|---|
| `index_photos` | the AI steps over the whole library |
| `fetch_object_model [--faces] [--check]` | the model files |
| `join_live_photos [--dry-run]` | iPhones' photos and clips listed apart become one photo, and motion photos are marked; files never change |
| `fix_orientation [--dry-run]` | the stored size of rotated photos, and video thumbnails made again; files never change |
| `screenshot_thumbnails` | every screenshot's thumbnail made again (monitors, device, size) |

## Errors

| Where | What happens |
|---|---|
| A file that can't be ingested | Logged with its traceback; the next file is ingested |
| A file that can't be opened, or shows less than a quarter of its picture | Stays in Ingest, listed with the reason (below) |
| Date | Falls back: EXIF → exiftool → file name → modification time |
| Details, thumbnail or hashes | Each step on its own: a failure is logged and the photo kept without it |
| exiftool missing, or a file it can't read | Logged; the video keeps what Pillow and OpenCV found |
| placewise not running | No place names; Maintenance fills them later |
| Another ingest of the same library | Skipped: the running one picks up what's new (a person who found nothing else new is told) |
| AI steps | Each on its own: a failure is logged with its traceback and the next step runs; inside a step, a photo that fails is logged and skipped |
| No onnxruntime, no model file, or the setting `""` | One log line; the step returns and writes nothing |

## Uploads (`webupload.py`)

Photos takes files dragged onto it from a computer. Each device chooses which library it uploads into (Photos ›
Libraries, the upload button on a library you own or edit; kept only on that device). Until it has one, a drop says
where to choose it: the library is never guessed.

- **One file per request, at most 1 GB** (`MAX_BYTES`), sent as the raw body (`?name=` its file name, `?modified=` its
  last-modified time, so a photo with no date inside is dated as on the device). Bigger files belong on the server's
  disk and its Ingest folder (rsync, Syncthing). nginx refuses a bigger body before Daphne sees it
  (`deploy/nginx.conf`, the `/upload` location).
- **Only photos, videos and RAW files**, by extension (`GET /api/v3/photos/upload-rules` lists them with the size
  limit), and never a file whose first bytes are an archive's or a program's, whatever it's called: nothing is ever
  unpacked. Pillow's pixel limit stops images that decode to too much.
- **Into Ingest, then a move.** The bytes go straight into `<library>/Ingest/Uploads/` under a hidden name (no ingest
  reads hidden files), on the library's own disk, and keep at least 1 GB of the disk free. Renamed (numbered if the
  name is waiting there already), the file is ingested as a move, waiting up to 20 seconds for a running ingest of
  the library: imported, the library file is the same file (a hard link) and the Ingest copy goes; one the library
  holds already goes at once. One that can't be imported yet (a RAW with no photo and no preview inside, a library still being
  ingested) stays in `Ingest/Uploads/`, and the next ingest picks it up.
- The answer is `new` (with the photo's id), `in` (held already, a Live Photo's clip gone with its photo, or routed to the screenshot library), `waiting`
  (202), or `broken` (202: it can't be opened and stays in Ingest, with the reason). New photos get `index_files` (and
  AI indexing when it's on) and a view refresh, as after any ingest.

