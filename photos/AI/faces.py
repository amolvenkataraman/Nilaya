"""Faces for Photos: YuNet finds them (OpenCV's FaceDetectorYN), AuraFace v1 turns each into 512 numbers (ONNX
Runtime). Who is who is worked out per account from those numbers (photos/people.py).

Part of the server's AI install: it needs onnxruntime and the two model files in PHOTOS_FACE_MODELS (fetched once
with `manage.py fetch_object_model --faces`; a blank setting switches faces off). Without them, start() logs one
line and returns None. Faces are looked for in the photos and videos of every library with face scanning on
(Album.faces, on by default; photos/people.py).

The models and every threshold are data: faces.json next to this file.
- "id": stored with each face (Face.model) and as the photo's done marker (ai_index_info["faces"]).
- "models": the detector and recognizer files, pinned URL and sha256 (fetch_object_model).
- "template", "crop": the five points (eyes, nose, mouth corners) a face is turned and scaled onto, in a
  crop x crop picture, before the recognizer sees it (the ArcFace alignment AuraFace was trained with).
- "decode": the picture is decoded with both sides >= this (shared with objects, photos/AI/pipeline.py).
- "detect": YuNet runs at the first long side; when it finds anything >= "second_pass_score", again at the second
  (small faces), on the same decoded picture.
- "min_score", "min_face" (px wide in the decoded picture), "min_sharpness" (Laplacian variance of the aligned
  face): faces below any of them are not kept.
- "cluster", "assign_similarity", "same_person" (merges to suggest): photos/people.py.
- "same_face": when a photo is looked at again (--force, a new model), a face whose box overlaps an old one by at
  least this much (intersection over union) is the same face: it keeps its id, so who it is (FaceAssignment) stays.
- Videos (frames sampled by photos/AI/pipeline.py): a face overlapping one in the frame before by "same_face" is
  taken to be the same person and isn't embedded again; of the faces left, those alike at cosine >=
  "video_same_person" are one person and only the biggest is kept, so a video adds one face per person in it.
  A video face's picture is its frame (Face.frame), read again when asked for, no side over 2 x "video_picture".
"""

import json
import logging
from pathlib import Path

import numpy as np
from django.conf import settings

logger = logging.getLogger(__name__)

DATA = json.loads(Path(__file__).with_name("faces.json").read_text())
MODEL_ID = DATA["id"]
MODELS = DATA["models"]
TEMPLATE = np.array(DATA["template"], dtype=np.float64)
CROP = DATA["crop"]
DIMS = 512
SAME_FACE = DATA["same_face"]
VIDEO_PICTURE = DATA["video_picture"]


def not_done():
    """Photos this model hasn't looked at (a Q): no marker, or another model's."""
    from django.db.models import Q
    return Q(ai_index_info__faces__isnull=True) | ~Q(ai_index_info__faces=MODEL_ID)


def model_dir():
    """The folder with the face models (PHOTOS_FACE_MODELS), or None when faces are switched off with a blank value."""
    path = getattr(settings, "PHOTOS_FACE_MODELS", Path(settings.BASE_DIR) / "models")
    return Path(path) if path else None


# ---------------------------------------------------------------- numbers (no Django, no models)

def direction(vector):
    """A vector as 512 int8 bytes (0.5 KB, cosine off by < 0.01): only its direction counts (cosine), so it's scaled
    to fill -127..127 and no scale is kept. Face embeddings and people's centroids alike."""
    return np.round(vector / max(float(np.abs(vector).max()), 1e-12) * 127).astype(np.int8).tobytes()


def vectors(blobs):
    """[embedding bytes] -> (n, 512) float32 unit vectors."""
    if not blobs:
        return np.zeros((0, DIMS), np.float32)
    return unit(np.frombuffer(b"".join(bytes(b) for b in blobs), np.int8).reshape(len(blobs), DIMS).astype(np.float32))


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def from_direction(blob):
    return vectors([blob])[0]


def same_faces(old, new, threshold=SAME_FACE):
    """Boxes (x, y, w, h) found before and now in one photo -> [(old index, new index)]: each pair overlapping by
    >= threshold (intersection over union), best overlaps first, each box in one pair at most."""
    if not old or not new:
        return []
    a, b = np.array(old, np.float64)[:, None], np.array(new, np.float64)[None]
    iw = np.clip(np.minimum(a[..., 0] + a[..., 2], b[..., 0] + b[..., 2]) - np.maximum(a[..., 0], b[..., 0]), 0, None)
    ih = np.clip(np.minimum(a[..., 1] + a[..., 3], b[..., 1] + b[..., 3]) - np.maximum(a[..., 1], b[..., 1]), 0, None)
    inter = iw * ih
    iou = inter / np.maximum(a[..., 2] * a[..., 3] + b[..., 2] * b[..., 3] - inter, 1e-12)
    pairs, used_old, used_new = [], set(), set()
    for i, j in zip(*np.unravel_index(np.argsort(-iou, axis=None), iou.shape)):
        if iou[i, j] < threshold:
            break
        if i not in used_old and j not in used_new:
            pairs.append((int(i), int(j)))
            used_old.add(i)
            used_new.add(j)
    return pairs


def clusters(vecs, similarity, k, block=1024):
    """Groups of faces: each face joined to those it and they both have among their k most similar (mutual
    k-nearest neighbours) at cosine >= similarity, then connected components. Rows in blocks, so memory stays at
    block x n however many faces there are. -> lists of row indexes, biggest first (singletons included)."""
    n = len(vecs)
    if n == 0:
        return []
    k = min(k, n - 1)
    neighbours = np.zeros((n, max(k, 0)), np.int64)
    for a in range(0, n, block):
        sim = vecs[a:a + block] @ vecs.T
        sim[np.arange(len(sim)), np.arange(a, a + len(sim))] = -1  # not its own neighbour
        if k:
            top = np.argpartition(-sim, k - 1, axis=1)[:, :k]
            # neighbours below the threshold don't count: -1
            ok = np.take_along_axis(sim, top, 1) >= similarity
            neighbours[a:a + block] = np.where(ok, top, -1)
    parent = np.arange(n)

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    near = [set(row[row >= 0].tolist()) for row in neighbours]
    for i in range(n):
        for j in near[i]:
            if i < j and i in near[j]:
                parent[find(i)] = find(j)
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    return sorted(groups.values(), key=len, reverse=True)


def distinct(faces, similarity):
    """Of faces alike (cosine >= similarity of their "vector"), only the biggest: one face per person."""
    kept = []
    for face in sorted(faces, key=lambda f: -f["box"][2]):
        if all(float(face["vector"] @ k["vector"]) < similarity for k in kept):
            kept.append(face)
    return kept


def similarity_transform(src, dst):
    """2x3 matrix of the rotation + uniform scale + shift that best takes points src onto dst (Umeyama)."""
    src_mean, dst_mean = src.mean(0), dst.mean(0)
    s, d = src - src_mean, dst - dst_mean
    u, sigma, vt = np.linalg.svd(d.T @ s / len(src))
    flip = np.diag([1.0, -1.0 if np.linalg.det(u) * np.linalg.det(vt) < 0 else 1.0])
    rotation = u @ flip @ vt
    scale = (sigma * np.diag(flip)).sum() / s.var(0).sum()
    shift = dst_mean - scale * rotation @ src_mean
    return np.hstack([scale * rotation, shift[:, None]])


# ---------------------------------------------------------------- the models

class Engine:
    """YuNet and AuraFace, loaded once per batch. `threads` caps the cores each uses."""

    def __init__(self, folder, threads=1):
        import cv2
        import onnxruntime as ort

        cv2.setNumThreads(max(1, int(threads)))
        self.detector = cv2.FaceDetectorYN.create(str(folder / MODELS["detector"]["file"]), "", (320, 320),
                                                  DATA["second_pass_score"], 0.3, 5000)
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = max(1, int(threads))
        opts.inter_op_num_threads = 1
        opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        opts.log_severity_level = 3
        self.session = ort.InferenceSession(str(folder / MODELS["recognizer"]["file"]), opts,
                                            providers=["CPUExecutionProvider"])
        self.input_name = self.session.get_inputs()[0].name

    def detect(self, rgb):
        """YuNet rows (x, y, w, h, 5 landmarks, score) in rgb's pixels: at the first size, then the second when
        the first found anything (small faces need it, most photos have none)."""
        import cv2
        height, width = rgb.shape[:2]
        found = np.zeros((0, 15), np.float32)
        for side in DATA["detect"]:
            s = min(1.0, side / max(width, height))
            size = (max(1, round(width * s)), max(1, round(height * s)))
            small = rgb if s == 1 else cv2.resize(rgb, size, interpolation=cv2.INTER_AREA)
            self.detector.setInputSize(size)
            _, faces = self.detector.detect(np.ascontiguousarray(small[:, :, ::-1]))  # YuNet wants BGR
            if faces is None:
                return found
            found = faces.copy()
            found[:, :14] /= s
            if s == 1:
                return found
        return found

    def embed(self, crop):
        x = (crop.astype(np.float32) - 127.5) / 127.5
        out = self.session.run(None, {self.input_name: x.transpose(2, 0, 1)[None]})[0][0]
        return unit(out.astype(np.float32))

    def find(self, image):
        """The faces worth keeping in one upright RGB PIL picture, aligned but not yet embedded: [dict(box=(x, y,
        w, h) as fractions, score, quality, crop)]."""
        import cv2

        from photos.AI.quality import sharpness
        rgb = np.asarray(image)
        height, width = rgb.shape[:2]
        out = []
        for row in self.detect(rgb):
            x, y, w, h = (float(v) for v in row[:4])
            if row[14] < DATA["min_score"] or w < DATA["min_face"]:
                continue
            matrix = similarity_transform(row[4:14].reshape(5, 2).astype(np.float64), TEMPLATE)
            crop = cv2.warpAffine(rgb, matrix, (CROP, CROP), borderValue=0)
            sharp = sharpness(cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY))
            if sharp < DATA["min_sharpness"]:
                continue
            x0, y0 = max(0.0, x), max(0.0, y)
            out.append({"box": (x0 / width, y0 / height, (min(width, x + w) - x0) / width,
                                (min(height, y + h) - y0) / height),
                        "score": float(row[14]), "quality": sharp, "crop": crop})
        return out


def missing():
    """Why faces can't run on this server (a sentence), or None when they can."""
    folder = model_dir()
    if folder is None:
        return "Faces are off on this server (PHOTOS_FACE_MODELS is blank)"
    import importlib.util
    if importlib.util.find_spec("onnxruntime") is None:
        return "onnxruntime isn't installed (pip install -r requirements-ai.txt)"
    absent = [m["file"] for m in MODELS.values() if not (folder / m["file"]).is_file()]
    if absent:
        return f"no {' or '.join(absent)} in {folder} (python manage.py fetch_object_model --faces)"
    return None


def load_engine():
    """The models, or None (after one log line) when faces are switched off, not installed or the files are missing."""
    why = missing()
    if why:
        logger.warning("Faces skipped: %s", why)
        return None
    return Engine(model_dir(), threads=getattr(settings, "PHOTOS_AI_THREADS", 1))


# ---------------------------------------------------------------- the pipeline step (photos/AI/pipeline.py)

def to_row(photo, face):
    """One found face as an unsaved Face row."""
    from photos.models import Face
    x, y, w, h = (min(10000, max(0, round(v * 10000))) for v in face["box"])
    return Face(photo=photo, frame=face["frame"], x=x, y=y, w=w, h=h, score=round(face["score"] * 1000),
                model=MODEL_ID, embedding=direction(face["vector"]), quality=min(32767, round(face["quality"])))


FOUND = ("frame", "x", "y", "w", "h", "score", "model", "embedding", "quality")  # what looking again rewrites


def _box(face):
    return face.x, face.y, face.w, face.h


class Step:
    """Photos and videos in libraries with face scanning on, not yet done with this model."""
    name = "faces"
    decode = DATA["decode"]

    def __init__(self, engine, force, albums):
        self.engine, self.force, self.albums = engine, force, albums
        self.albums_done = set()
        self.moved = False  # faces looked at again kept their ids but have new numbers: people need new centroids

    def wants(self, photo):
        if photo.album_id not in self.albums:
            return False
        return self.force or (photo.ai_index_info or {}).get("faces") != MODEL_ID

    def look(self, image):
        return self.engine.find(image)

    def embedded(self, photo, found):
        """[(frame, faces found in it)] -> the faces to keep, embedded (a video's: one per person, see above)."""
        kept, before = [], []
        for frame, faces in found:
            same = {j for _, j in same_faces([f["box"] for f in before], [f["box"] for f in faces])}
            kept += [{**f, "frame": frame, "vector": self.engine.embed(f["crop"])}
                     for j, f in enumerate(faces) if j not in same]
            before = faces
        return distinct(kept, DATA["video_same_person"]) if photo.video else kept

    def save(self, photo, found):
        from django.db import transaction

        from photos.models import Album, Face
        if not Album.objects.filter(id=photo.album_id, faces=True).exists():
            return  # the library's face scanning was switched off while this batch ran
        found = [to_row(photo, f) for f in self.embedded(photo, found)]
        with transaction.atomic():
            # Looked at again (--force, a new model): a face found where one was keeps its id, and so who it is
            old = list(Face.objects.select_for_update().filter(photo=photo).only("id", "frame", "x", "y", "w", "h"))
            for frame in {f.frame for f in found}:
                was, now = [f for f in old if f.frame == frame], [f for f in found if f.frame == frame]
                for i, j in same_faces([_box(f) for f in was], [_box(f) for f in now]):
                    now[j].id = was[i].id
            again = [f for f in found if f.id]
            Face.objects.filter(photo=photo).exclude(id__in=[f.id for f in again]).delete()  # gone
            Face.objects.bulk_update(again, FOUND)
            Face.objects.bulk_create([f for f in found if not f.id])
        self.moved = self.moved or bool(again)
        photo.merge_ai_index_info(faces=MODEL_ID)
        self.albums_done.add(photo.album_id)
        print(f"Photo {photo.id}{' (video)' if photo.video else ''}: {len(found)} face{'s' if len(found) != 1 else ''}")

    def finish(self):
        from photos import people
        if self.albums_done:
            people.update_for_albums(sorted(self.albums_done), recentre=self.moved)


def start(force=False):
    from photos import people
    albums = people.scanned_albums()
    if not albums:
        return None  # no library has face scanning on: nothing to look at, and the models aren't loaded
    engine = load_engine()
    return Step(engine, force, albums) if engine is not None else None
