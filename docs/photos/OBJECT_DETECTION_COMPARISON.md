# Object detection: YOLO11n Objects365 (ultralytics) → D-FINE-N COCO (ONNX Runtime)

December 2026. Photos' object tags moved from ultralytics' YOLO11n trained on Objects365 (AGPL-3.0, PyTorch) to
D-FINE-N trained on COCO (Apache-2.0) on ONNX Runtime (MIT). This is the check, on the owner's own photos, of what
that changes: tags lost, tags gained, speed, memory, install size and licences. How it runs:
[ETL_PIPELINES.md](ETL_PIPELINES.md#2-ai-indexing--photosai-and-ai_index_photos).

## Verdict

**Same or better on the things photos are of; 80 classes instead of 365; cheaper than the old model; and nothing
trained on Objects365.**

- **Why COCO:** Objects365's terms are "for the academic purpose only", and D-FINE's own README says Objects365
  checkpoints "should not be assumed to be commercially cleared". The old YOLO11n file had that problem (plus the
  AGPL), and so did D-FINE-S Objects365, the first replacement tried (below). COCO's annotations are CC BY 4.0.
  Objects365→COCO fine-tunes (`*_obj2coco`) were not considered: same data, same risk.
- **Kept:** on the classes COCO has, D-FINE-N keeps **92%** of the old model's tags (278 of 302; most of the 24 it
  drops were the old model's mistakes: pizza on curry and salad, an elephant that was a rock, a cup that was a
  phone). People, cars, buses, trains, boats, bicycles, animals, phones, laptops, TVs, cups, bottles, chairs, beds,
  food like pizza, cake and sandwiches: all found as often or more often than before (table below).
- **Lost:** 285 of Objects365's classes. In 400 photos, 89 labels the old models used have no COCO class: 8 are
  still found under a broader one (SUV, van, sports car → car; pickup, fire truck, ambulance → truck; sailboat,
  ship → boat); **32 are common** (glasses, hats, shoes, street lights, lamps, plates, flags, watches and jewellery,
  mirrors, shelves, traffic signs, flowers, some foods, balloons, tents, fish); 49 are niche (power outlets,
  awnings, traffic cones, chopsticks, urinals...). [Full list](#what-is-lost). That is 44% of the old model's tags (240 of
  542), but the subject of a photo is almost never one of them: only **12 photos** the old model tagged get no tag
  now (6 for street lights alone).
- **Photos with no tag:** **107** of 400 (old model 159; D-FINE-S Objects365 92).
- **Cost:** **164 ms per photo** on one laptop core (old 198, D-FINE-S Objects365 495), **216 MB** peak RAM (old
  602), a **15 MB** model file (old 5.8, D-FINE-S 42). 80,000 photos take ~3.7 h of one core.

**Size picked: D-FINE-N.** D-FINE-S COCO (published COCO AP 48.5 against N's 42.8) agrees with N on 76-81% of the
tags and finds a few more of the right ones (luggage, birds, stop signs), at 2.4× the CPU and 1.6× the RAM: about 12
of the 36 tags only S gave (sampled) were right, about 8 of the 36 only N gave. Not worth 2.4×; S is a drop-in
(`PHOTOS_OBJECTS_MODEL`, same 80 labels) on a fast server.

**Others looked at, briefly:** RT-DETRv2-S (Apache-2.0, ONNX on Hugging Face): COCO AP 48.1 at 60 GFLOPs, worse
per cost than D-FINE-S (48.5 at 25). DEIM-D-FINE-N (Apache-2.0): AP 43.0, the same as D-FINE-N within noise, and
no ready ONNX export. DEIMv2 (now under its own "DEIMv2 License", not Apache; S and larger also on DINOv3-derived
backbones): not considered.

**Threshold 0.5** stays: 0.4 tags 18 more photos (89 untagged instead of 107) with ~190 more tags, but where N and
S disagree, N's tags scored 0.50-0.60 are already mostly wrong, and 0.4-0.5 adds more of those.

## What changes in the app

- `photos/AI/objects.json` (new) holds the model (file, pinned URL, sha256), the threshold, the 80 labels and the
  search words. Each COCO class is stored as the **Objects365 id** of the same thing, with the name those tags had
  ("tv" → 37 "Monitor / Tv", "bird" → 56 "Wild Bird", "suitcase" → 120 "Luggage", "teddy bear" → 70 "Stuffed
  Toy"), so existing tags for those classes and the searches for them keep working, and nothing needs migrating.
- Ids from the old model that the 80 don't cover stay stored but are not shown (photo details, Browse) or
  searchable; `index_photos --feature=objects --force` replaces them.
- Search groups and synonyms lose the classes that went (shoes, lights; the Objects365 bird, food, fruit and
  vegetable kinds): "bird", "vehicle", "food", "animal", "pet", "computer", "bag", "ball" still work.

## How it was measured

- **Photos:** 400 of the owner's photos, read-only (280 camera and 117 phone JPEGs taken evenly through each folder,
  plus 3 PNG screenshots): streets, people, food, interiors, a zoo, boats, trains. No photo was written; overlays are
  small copies.
- **Models:** YOLO11n Objects365 (`yolo11n_object365.pt`, the old production model, run as production ran it:
  ultralytics, tags ≥ 0.4); D-FINE-S Objects365 (the first replacement); D-FINE-N and D-FINE-S COCO. The D-FINE
  files all run through `photos/AI/dfine.py` exactly as production does (JPEG decoded at reduced scale, 640×640,
  ONNX Runtime 1.32, one thread).
- **COCO → stored ids:** each run's COCO labels were mapped to the stored ids (`objects.json`) and compared as Photos
  stores tags: the set of ids per photo.
- **Judging:** a tag only one model gives isn't automatically wrong, so disagreements were looked at (contact sheets
  of crops; side-by-side overlays).
- **Speed and memory:** one process per model under `nice -n 19 taskset -c 0`, one thread; CPU time per photo
  (decode + pre-processing + model + post-processing; median of 399, first photo left out); peak RSS from
  `getrusage`. Intel i7-9750H laptop (AVX2), shared with other work: ±10%.
- Scripts, raw results, contact sheets and overlays: `localdev/data/ai-compare/` (gitignored: they show the owner's
  photos).

### The ONNX files

- **D-FINE-N:** [onnx-community/dfine-nano-coco-ONNX](https://huggingface.co/onnx-community/dfine-nano-coco-ONNX),
  revision `89df95b0`, `onnx/model.onnx`, 15,434,994 bytes, sha256
  `f7febe9695cd6f71120abbeb0642d3d6b6c6bcc36f0ba1d79b66d302b5860814`. A conversion of
  [ustc-community/dfine-nano-coco](https://huggingface.co/ustc-community/dfine-nano-coco) (the transformers port of
  the official checkpoint). **Don't use the older `onnx-community/dfine_n_coco-ONNX`** (April 2025): it was
  converted before ustc-community's "Fix weights" commit (August 2025) and is visibly broken (scores squashed below
  ~0.6; it tagged a person in 41 of the 137 photos the old model did).
- **D-FINE-S COCO** (tried, not picked): `onnx-community/dfine_s_coco-ONNX` revision `a3cf0314`, 41,535,197 bytes,
  sha256 `cd8a49a945feda6d28c6304ae8ae85c2759ba1d78a5a83a22c5ce8db82ef7238`.
- Same inputs and outputs as the Objects365 export (`pixel_values` → `logits` (300, 80), `pred_boxes`), same
  pre-processing (`preprocessor_config.json`: 640×640, bilinear, ×1/255, no normalisation). `dfine.py`'s numpy
  pre- and post-processing was checked against PyTorch + transformers on the Objects365 export (same detections,
  scores within 1e-3); COCO's 80 labels have no unused "None" label, so labels map straight through `objects.json`.

## Agreement, 400 photos

Tags = (photo, label) pairs, compared as stored ids. Old model at its production threshold, 0.4.

| Model, threshold | Tags per photo | Photos with no tag | Labels in use | Old tags kept (all) | Old tags kept (COCO's 80) |
|---|---:|---:|---:|---:|---:|
| YOLO11n Objects365 ≥ 0.4 (old) | 1.35 | 159 | 74 | | |
| D-FINE-S Objects365 ≥ 0.5 | 2.97 | 92 | 134 | 91% | |
| **D-FINE-N COCO ≥ 0.5 (production)** | **1.65** | **107** | **62** | **51%** | **92%** |
| D-FINE-N COCO ≥ 0.4 | 2.12 | 89 | 66 | 53% | |
| D-FINE-S COCO ≥ 0.5 | 1.75 | 106 | 66 | 52% | 94% |
| D-FINE-S COCO ≥ 0.4 | 2.30 | 76 | 71 | 53% | |

D-FINE-N at 0.5 gives 658 tags: 431 of them D-FINE-S Objects365 gives too (its best-agreeing classes: person, car,
traffic light, chair, phone, cup, laptop). 25 photos D-FINE-S Objects365 tagged get no tag from D-FINE-N; their
tags were street lights (8), boats and sailboats (5), people far away (3), flags, cars, birds, awnings, lamps.

### Photos per label, COCO's classes

| Label | Old ≥ 0.4 | D-FINE-S O365 ≥ 0.5 | **N ≥ 0.5** | S COCO ≥ 0.5 | N ≥ 0.4 |
|---|---:|---:|---:|---:|---:|
| person | 137 | 190 | **168** | 176 | 183 |
| car | 47 | 75 | **73** | 74 | 83 |
| traffic light | 10 | 27 | **28** | 33 | 40 |
| chair | 12 | 27 | **24** | 30 | 31 |
| dining table | 1 | 7 | **30** | 31 | 36 |
| monitor / tv | 10 | 15 | **25** | 20 | 30 |
| cell phone | 3 | 24 | **20** | 24 | 21 |
| spoon | 0 | 10 | **18** | 18 | 18 |
| backpack | 4 | 13 | **16** | 11 | 26 |
| train | 5 | 5 | **15** | 17 | 19 |
| cup | 12 | 21 | **14** | 18 | 20 |
| bowl | 5 | 10 | **14** | 19 | 19 |
| boat | 4 | 11 | **13** | 12 | 17 |
| book | 2 | 4 | **13** | 12 | 16 |
| bottle | 6 | 17 | **13** | 10 | 18 |
| clock | 3 | 7 | **13** | 10 | 16 |
| truck | 1 | 4 | **12** | 16 | 25 |
| laptop | 5 | 14 | **11** | 15 | 17 |
| refrigerator | 0 | 3 | **10** | 8 | 12 |
| bench | 0 | 7 | **9** | 9 | 16 |
| potted plant | 0 | 4 | **9** | 10 | 13 |
| bus | 2 | 8 | **7** | 10 | 13 |
| pizza | 6 | 6 | **7** | 8 | 7 |
| handbag | 6 | 22 | **6** | 9 | 12 |
| bed | 2 | 2 | **6** | 5 | 7 |
| couch | 2 | 5 | **5** | 3 | 7 |
| stop sign | 3 | 5 | **4** | 8 | 7 |
| kite | 0 | 0 | **4** | 4 | 5 |
| donut | 0 | 0 | **4** | 3 | 4 |
| cake | 0 | 0 | **3** | 4 | 5 |
| motorcycle | 1 | 1 | **3** | 3 | 5 |
| bicycle | 2 | 2 | **2** | 3 | 3 |
| bird | 0 | 2 | **2** | 5 | 6 |
| dog | 0 | 0 | **2** | 2 | 2 |
| suitcase (luggage) | 1 | 0 | **1** | 8 | 5 |
| cat | 0 | 1 | **0** | 1 | 3 |

(The sample has few pets; "dining table" includes desks and counters with food on them, COCO's definition.)
Handbags and suitcases are where D-FINE-N is weakest; D-FINE-S COCO finds more of them.

## What is lost

Every label the old model (≥ 0.4) or D-FINE-S Objects365 (≥ 0.5) gave in the 400 photos that has no COCO class.
"Covered" = still tagged, under a broader COCO class (counted on these photos). "Common" = in many of these photos,
or something a family plausibly searches for; "niche" = neither.

| Label (stored id) | Photos, YOLO11n ≥ 0.4 | Photos, D-FINE-S O365 ≥ 0.5 | Verdict |
|---|---:|---:|---|
| street lights (11) | 39 | 67 | **common** (street furniture) |
| glasses (7) | 33 | 49 | **common** (incl. sunglasses) |
| suv (34) | 20 | 47 | covered: tagged car (46 of 47 photos) |
| hat (4) | 16 | 36 | **common** |
| other shoes (3) | 1 | 32 | **common** (shoes; the wearer is tagged person) |
| desk (9) | 10 | 31 | **common** (8 of 32 get "dining table") |
| sneakers (1) | 8 | 29 | **common** (shoes) |
| lamp (6) | 4 | 28 | **common** |
| plate (15) | 20 | 22 | **common** |
| bracelet (14) | 11 | 20 | **common** (jewellery) |
| flag (27) | 5 | 14 | **common** |
| watch (42) | 5 | 14 | **common** |
| cabinet / shelf (12) | 4 | 13 | **common** |
| mirror (79) | 4 | 13 | **common** |
| storage box (20) | 1 | 11 | niche |
| trash bin can (44) | 6 | 11 | niche |
| power outlet (80) | 3 | 9 | niche |
| traffic sign (89) | 9 | 9 | **common** (COCO has only stop signs) |
| necklace (32) | 6 | 8 | **common** (jewellery) |
| rice (237) | 0 | 8 | **common** (food) |
| van (49) | 0 | 7 | covered: tagged car / truck (7 of 7) |
| sailboat (72) | 3 | 7 | covered: tagged boat (5 of 8) |
| pickup truck (87) | 2 | 7 | covered: tagged truck / car (7 of 7) |
| bread (62) | 5 | 6 | **common** (food) |
| flower (23) | 1 | 5 | **common** |
| speaker (41) | 2 | 5 | niche |
| picture / frame (16) | 1 | 4 | niche |
| carpet (60) | 1 | 4 | niche |
| traffic cone (66) | 0 | 4 | niche |
| awning (74) | 0 | 4 | niche |
| air conditioner (83) | 0 | 4 | niche |
| leather shoes (22) | 0 | 3 | **common** (shoes) |
| pillow (28) | 3 | 3 | niche |
| ring (33) | 0 | 3 | **common** (jewellery) |
| stool (47) | 0 | 3 | niche |
| toiletry (105) | 1 | 3 | niche |
| dessert (128) | 0 | 3 | **common** (food) |
| surveillance camera (138) | 0 | 3 | niche |
| cutting / chopping board (166) | 0 | 3 | niche |
| belt (36) | 0 | 2 | niche |
| slippers (45) | 0 | 2 | **common** (shoes) |
| faucet (76) | 2 | 2 | niche |
| napkin (102) | 0 | 2 | niche |
| other fish (103) | 2 | 0 | **common** (aquariums, fishing) |
| trolley (124) | 0 | 2 | niche |
| stroller (130) | 0 | 2 | **common** (family photos) |
| crane (131) | 2 | 2 | niche |
| gas stove (149) | 0 | 2 | niche |
| chopsticks (162) | 0 | 2 | niche |
| pie (171) | 0 | 2 | niche |
| fire truck (188) | 1 | 2 | covered: tagged truck |
| wallet / purse (238) | 0 | 2 | niche |
| helmet (17) | 0 | 1 | **common** |
| boots (29) | 0 | 1 | **common** (shoes) |
| barrel / bucket (48) | 0 | 1 | niche |
| sandals (51) | 0 | 1 | **common** (shoes) |
| basket (52) | 1 | 1 | niche |
| pen / pencil (54) | 1 | 1 | niche |
| canned (64) | 1 | 1 | niche |
| lifesaver (68) | 0 | 1 | niche |
| tent (77) | 0 | 1 | **common** |
| balloon (90) | 1 | 0 | **common** (parties) |
| pot (95) | 1 | 1 | niche |
| hanger (100) | 1 | 1 | niche |
| blackboard / whiteboard (101) | 1 | 1 | niche |
| tomato (107) | 0 | 1 | niche |
| lantern (108) | 0 | 1 | niche |
| telephone (123) | 0 | 1 | niche |
| sports car (126) | 1 | 1 | covered: tagged car |
| scooter (129) | 0 | 1 | niche |
| piano (142) | 0 | 1 | **common** |
| strawberry (155) | 0 | 1 | niche |
| coffee table (167) | 0 | 1 | niche |
| cookies (174) | 0 | 1 | niche |
| radiator (175) | 0 | 1 | niche |
| egg (185) | 0 | 1 | niche |
| converter (190) | 0 | 1 | niche |
| hamburger (200) | 0 | 1 | **common** (food) |
| ship (211) | 0 | 1 | covered: tagged boat |
| washing machine / drying machine (220) | 0 | 1 | niche |
| ice cream (227) | 0 | 1 | **common** (food) |
| french fries (230) | 1 | 0 | niche |
| tablet (243) | 0 | 1 | niche |
| ambulance (248) | 0 | 1 | covered: tagged truck / car |
| cheese (280) | 0 | 1 | niche |
| notepaper (281) | 0 | 1 | niche |
| pasta (285) | 0 | 1 | niche |
| steak (304) | 0 | 1 | niche |
| urinal (325) | 0 | 1 | niche |

**Not in these 400 photos but in Objects365, and lost too** (plausible in a family library): deer, monkey, lion,
camel, dolphin, rabbit, pig, butterfly, goldfish; guitar, violin, drum, microphone, candle, trophy, medal; swing,
slide, wheelchair; hot-air balloon, helicopter; sushi, noodles, dumplings. Still covered by COCO: duck, goose,
swan, pigeon, penguin, chicken (→ bird); football, basketball, tennis ball... (→ sports ball, stored as "Other
Balls"); teddy bears (→ "Stuffed Toy").

**If a lost class matters,** the way back is a model trained on commercially usable data with those classes
added (see [Own model](#own-model-later)): Open Images has Flower, Glasses, Sunglasses, Hat, Footwear, Street
light, Lamp, Flag, Balloon, Tent, Fish, Watch, Necklace, Plate and many foods.

## Who was right: D-FINE-N against D-FINE-S COCO

They share 534 tags at 0.5; S alone gives 165, N alone 124.

- **Only D-FINE-S (sample of 36):** about 12 right (a pickup truck, a gaming chair, bowls of food, distant people,
  small traffic lights, a chair on a stage); about 24 wrong (a rock called a cow, a tree called broccoli, an Android
  figure called a person and an apple, a dashboard called a motorcycle, a house called a stop sign, flowers called
  a vase, posters called a laptop).
- **Only D-FINE-N (sample of 36):** about 8 right (an oven, a car, a keyboard, a clock tower, a bear on a sign,
  a person on a poster); about 28 wrong (a book called a bed, a hillside road called a bird, a pinwheel called a
  kite, idli called a donut, a cube shelf called a keyboard), nearly all scored 0.50-0.60.

Sheets: `localdev/data/ai-compare/coco/only_S_coco.jpg`, `only_N_coco.jpg`; overlays against D-FINE-S Objects365
in `.../coco/overlays/`. On a street of parked cars both find every car and pedestrian; D-FINE-S Objects365 adds
the street lights and calls the vans and SUVs what they are.

## Speed, memory, size

One laptop core, one thread, CPU time per photo (median of 399; decode included, ~43 ms of it).

| | YOLO11n O365 (ultralytics, PyTorch) | D-FINE-S O365 | **D-FINE-N COCO** | D-FINE-S COCO |
|---|---:|---:|---:|---:|
| Classes | 365 | 365 | **80** | 80 |
| ms per photo | 198 | 495 | **164** | 392 |
| ms per video frame (full-size frame decode included) | — | 750–900 | **~530** | — |
| 80,000 photos, one core | 4.4 h | 11 h | **3.7 h** | 8.7 h |
| Peak RSS, one process | 602 MB | 342 MB | **216 MB** | 348 MB |
| RSS with the model loaded | 271 MB | 133 MB | **108 MB** | 142 MB |
| Model load | 1.5 s | 0.4 s | **0.3 s** | 0.3 s |
| Model file | 5.8 MB | 42.1 MB | **15.4 MB** | 41.5 MB |
| Published AP (own dataset) | 12.8 (Objects365) | 31.0 (Objects365) | **42.8 (COCO)** | 48.5 (COCO) |
| Weights / code licence | AGPL-3.0 | Apache-2.0 | **Apache-2.0** | Apache-2.0 |
| Training data | Objects365 (academic only) | Objects365 (academic only) | **COCO (CC BY 4.0)** | COCO (CC BY 4.0) |

Two phone videos (23 and 16 frames): 12.2 s and 8.6 s of CPU, tagged person, chair, TV, bed, sink, fridge,
microwave, hair dryer / person, book, TV, traffic light, truck, laptop, mouse.

Install size (fresh venvs, Python 3.12, site-packages):

| | Size | Packages |
|---|---:|---:|
| **onnxruntime + numpy + Pillow** (`requirements-ai.txt` and what it pulls) | **148 MB** (onnxruntime 73 MB) | 6 |
| ultralytics + PyTorch CPU build | 1,413 MB (torch 747 MB) | 39 |
| ultralytics as plain `pip install ultralytics` resolves on x86-64 Linux | several GB more: the CUDA build of torch plus 16 `nvidia-*` packages and triton | |
| opencv-python → opencv-python-headless (base install, for video) | 288 MB → 172 MB | |

## Licences

| Component | Licence |
|---|---|
| D-FINE code ([Peterande/D-FINE](https://github.com/Peterande/D-FINE)) | Apache-2.0 |
| D-FINE-N COCO weights ([ustc-community/dfine-nano-coco](https://huggingface.co/ustc-community/dfine-nano-coco)) | Apache-2.0 (model card); trained on COCO only |
| ONNX export ([onnx-community/dfine-nano-coco-ONNX](https://huggingface.co/onnx-community/dfine-nano-coco-ONNX)) | Apache-2.0 (model card); a conversion of the checkpoint above |
| COCO annotations | CC BY 4.0 (COCO Consortium) |
| COCO images | not the Consortium's: Flickr images, used under Flickr's terms of use and each photo's own licence |
| Backbone pre-training | HGNetv2-B0 from PaddleClas (Apache-2.0), pre-trained on ImageNet before D-FINE's COCO training |
| onnxruntime | MIT; pulls numpy (BSD-3), protobuf (BSD-3), flatbuffers (Apache-2.0), packaging (Apache-2.0 / BSD-2) |
| Pillow (base install) | MIT-CMU (HPND) |

No GPL, AGPL or LGPL in the AI install, and no Objects365. What remains, as for almost every public detector:

- **Training images.** The weights were learnt from COCO's Flickr photos (many CC BY / CC BY-NC / CC BY-ND) and
  the backbone from ImageNet (images under their owners' copyright; ImageNet's terms are for non-commercial
  research). Whether model weights carry their training images' terms is unsettled; common practice treats weights
  from these datasets as usable commercially, and no image or annotation is redistributed with Nilaya (the model
  file is downloaded from its publisher, not shipped). For a licence or add-on sale, say so in the notices:
  "object detection: D-FINE-N (Apache-2.0), trained on COCO (annotations CC BY 4.0)".
- **OpenCV in the base install** (video frames, blur score) is Apache-2.0, but its PyPI wheels bundle FFmpeg
  (LGPL-2.1+, as separate shared libraries) and libgfortran (GPL-3 with the GCC runtime exception).
  `opencv-python-headless` drops the Qt (LGPL) and X11 libraries the old `opencv-python` wheel carried.

## Own model later

A 22 GB GPU is enough to train D-FINE-N or -S at 640 px on hand-picked classes (COCO's 80 plus flowers, glasses,
hats, shoes, street lights, lamps, flags, balloons, tents, fish, foods...), fine-tuning from the COCO checkpoint:

- **Data that allows commercial use:** [Open Images V7](https://storage.googleapis.com/openimages/web/factsfigures_v7.html)
  (600 box classes, 16M boxes; annotations CC BY 4.0 by Google; images listed as CC BY 2.0, which Google doesn't
  guarantee per image: keep the attribution list); COCO (annotations CC BY 4.0); [LVIS](https://www.lvisdataset.org/)
  (1,203 classes on COCO's images; annotations CC BY 4.0). Not Objects365, and nothing labelled "non-commercial".
- **Code:** D-FINE's own training code (Apache-2.0; custom datasets in COCO JSON format; starts from the Apache-2.0
  COCO checkpoint), or DEIM / RT-DETRv2 (both Apache-2.0). Not ultralytics (AGPL-3.0, which Ultralytics applies
  to trained weights too) and not DEIMv2 (own licence).
- **Out:** export with D-FINE's `export_onnx.py`, write the new labels and ids into `objects.json`, publish the file
  with its sha256. The app needs no code change.
