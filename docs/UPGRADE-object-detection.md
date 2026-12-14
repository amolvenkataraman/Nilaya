# Upgrade: object detection without ultralytics

> **A v2 upgrade (9 December 2026), part of v2-final.** A 3.0 server already runs this model: there's nothing to
> do. The steps below are for a v2 server older than that, on its way to v2-final before
> [the move to 3.0](v3/CUTOVER.md); they use v2's paths (`/opt/Comptech`, `Comptech.sh`). How object detection works
> and is installed today: [photos/ETL_PIPELINES.md](photos/ETL_PIPELINES.md#object-detection).

Photos' object tags now come from **D-FINE-N trained on COCO** (Apache-2.0 weights, COCO annotations CC BY 4.0)
run with **ONNX Runtime** (MIT) instead of ultralytics' YOLO11n trained on Objects365 (AGPL-3.0 code, academic-only
training data). PyTorch goes too. Object detection becomes an optional install, the three AI indexing steps
(duplicates, quality, objects) no longer stop each other when one fails, and the Celery worker count follows the
machine.

**Tags:** 80 COCO classes instead of 365. People, vehicles, animals, phones, laptops, TVs and everyday food and
kitchen things are all still tagged (and found more often); what goes is mostly accessories and clothing
(glasses, hats, shoes, watches, jewellery), street furniture (street lights, signs, flags), household items
(lamps, plates, mirrors, shelves) and anything more specific than COCO's classes (SUV and van are tagged "car",
sailboat "boat"). The full list, with counts on 400 of the owner's photos:
[photos/OBJECT_DETECTION_COMPARISON.md](photos/OBJECT_DETECTION_COMPARISON.md#what-is-lost). Stored ids keep their
meaning: the 80 classes are stored with the ids and names they had, so existing tags for them keep working.

## What changed for deployment

| What | Change |
|---|---|
| Python packages | `ultralytics` (and with it PyTorch) leaves `requirements.txt`. `requirements-ai.txt` (new) holds `onnxruntime`. `opencv-python` becomes `opencv-python-headless` (same `cv2`, without Qt/X11) |
| Model file | `models/dfine_n_coco.onnx`, 15 MB, fetched once with `python manage.py fetch_object_model` (pinned URL and sha256 in `photos/AI/objects.json`; downloads only with `ONLINE_MODE` on). `models/yolo11n_object365.pt` is no longer used |
| Settings | new `PHOTOS_OBJECTS_MODEL` (the file; `""` = object detection off) and `PHOTOS_AI_THREADS` (1); `PHOTOS_AI_INDEX_ON_INGEST` unchanged |
| Celery | `Comptech.sh` starts the worker with `--concurrency` = cores − 1, between 1 and 4, unless `CELERY_CONCURRENCY` is set (was always 4) |
| Cost | ~0.17 s of one core per new photo (YOLO11n: ~0.2 s); ~220 MB RAM per worker while it indexes (YOLO11n with PyTorch: ~600 MB) |
| Database | nothing to migrate. New tags also record `ai_index_info["objects_model"]`. Old tags for the 285 classes the new model doesn't have stay stored but are no longer shown or searchable; re-tag (step 5) to replace them |

## Step by step

In `/opt/Comptech`, venv active:

1. **Code and packages.** Swap OpenCV first (both packages install the same `cv2` folder, so removing one after
   installing the other breaks it):
   ```bash
   git pull
   pip uninstall -y opencv-python
   pip install -r requirements.txt -r requirements-ai.txt
   python -c "import cv2, onnxruntime; print(cv2.__version__, onnxruntime.__version__)"
   ```
   Leave out `-r requirements-ai.txt` for a server without object tags (a Pi, say); Photos then works without them.
2. **The model**, once:
   ```bash
   python manage.py fetch_object_model          # needs ONLINE_MODE on; offline it prints the curl + sha256sum to run elsewhere
   python manage.py fetch_object_model --check  # "OK (dfine-n-coco, sha256 matches)"
   ```
3. **Remove ultralytics and PyTorch** (about 1 GB):
   ```bash
   pip uninstall -y ultralytics ultralytics-thop torch torchvision
   pip check
   ```
   `pip check` may list other packages only ultralytics needed (matplotlib, polars, scipy, ...): uninstall those that
   nothing else needs, or leave them. `models/yolo11n_object365.pt` and `~/.config/Ultralytics/` can go.
4. **Restart** Daphne and the Celery worker (windows 0 and 2), or run `/opt/Comptech/Comptech.sh` on a fresh start.
   The worker's first line shows `concurrency: N (prefork)`. To choose: `CELERY_CONCURRENCY=2 /opt/Comptech/Comptech.sh`.
5. **Re-tag the library** with the new model (recommended; until then old photos keep their old tags, of which only
   the 80 COCO classes are shown and searchable; new photos get the new model):
   `python manage.py index_photos --feature=objects --force` in a tmux window. About 0.17 s a photo per core:
   80,000 photos take ~4 h on one core.

## Rolling back

Check out the previous commit, `pip install ultralytics opencv-python` (after `pip uninstall -y opencv-python-headless`),
put back `models/yolo11n_object365.pt` and restart. Tags written by D-FINE stay and are read the same way (they
use the same ids).
