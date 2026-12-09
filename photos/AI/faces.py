"""Faces for Photos: YuNet finds them (OpenCV's FaceDetectorYN), AuraFace v1 turns each into 512 numbers (ONNX
Runtime). Who is who is worked out per account from those numbers (photos/people.py).

Optional twice over: it needs the AI install (onnxruntime) and the two model files in PHOTOS_FACE_MODELS (fetched
once with `manage.py fetch_object_model --faces`), and it only looks at photos an account with faces switched on
can see (biometric data: opt-in). Without the install or files, start() logs one line and returns None.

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
- "cluster", "assign_similarity": photos/people.py.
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


def not_done():
    """Photos this model hasn't looked at (a Q): no marker, or another model's."""
    from django.db.models import Q
    return Q(ai_index_info__faces__isnull=True) | ~Q(ai_index_info__faces=MODEL_ID)


def model_dir():
    """The folder with the face models (PHOTOS_FACE_MODELS), or None when faces are switched off with a blank value."""
    path = getattr(settings, "PHOTOS_FACE_MODELS", Path(settings.BASE_DIR) / "models")
    return Path(path) if path else None


# ---------------------------------------------------------------- numbers (no Django, no models)

def quantize(vector):
    """A unit vector -> (512 int8 bytes, float16 scale as its 16 bits): 0.5 KB a face, cosine off by < 0.01."""
    scale = np.float16(max(float(np.abs(vector).max()), 1e-6) / 127)
    q = np.clip(np.round(vector / np.float32(scale)), -127, 127).astype(np.int8)
    return q.tobytes(), int(np.array([scale]).view(np.uint16)[0])


def vectors(rows):
    """[(embedding bytes, scale bits)] -> (n, 512) float32 unit vectors."""
    if not rows:
        return np.zeros((0, DIMS), np.float32)
    q = np.frombuffer(b"".join(bytes(e) for e, _ in rows), np.int8).reshape(len(rows), DIMS).astype(np.float32)
    v = q * np.array([s for _, s in rows], np.uint16).view(np.float16).astype(np.float32)[:, None]
    return unit(v)


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def direction(vector):
    """A centroid as 512 int8 bytes: only its direction counts (cosine), so it's scaled to fill -127..127."""
    return np.round(vector / max(float(np.abs(vector).max()), 1e-12) * 127).astype(np.int8).tobytes()


def from_direction(blob):
    return unit(np.frombuffer(bytes(blob), np.int8).astype(np.float32))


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

    def faces(self, image):
        """The faces worth keeping in one upright RGB PIL picture: [dict(box=(x, y, w, h) as fractions, score,
        quality, vector)]."""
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
                        "score": float(row[14]), "quality": sharp, "vector": self.embed(crop)})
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
    embedding, scale = quantize(face["vector"])
    x, y, w, h = (min(10000, max(0, round(v * 10000))) for v in face["box"])
    return Face(photo=photo, x=x, y=y, w=w, h=h, score=round(face["score"] * 1000), model=MODEL_ID,
                embedding=embedding, scale=scale, quality=min(32767, round(face["quality"])))


class Step:
    """Photos (not videos) in libraries an account with faces on can see, not yet done with this model."""
    name = "faces"
    decode = DATA["decode"]

    def __init__(self, engine, force, albums):
        self.engine, self.force, self.albums = engine, force, albums
        self.albums_done = set()

    def wants(self, photo):
        if photo.video or photo.album_id not in self.albums:
            return False
        return self.force or (photo.ai_index_info or {}).get("faces") != MODEL_ID

    def index(self, photo, image):
        from django.db import transaction

        from photos.models import Face
        found = self.engine.faces(image)
        with transaction.atomic():
            Face.objects.filter(photo=photo).delete()  # a new model (or --force): its faces replace the old ones
            Face.objects.bulk_create([to_row(photo, f) for f in found])
        photo.merge_ai_index_info(faces=MODEL_ID)
        self.albums_done.add(photo.album_id)
        print(f"Photo {photo.id}: {len(found)} face{'s' if len(found) != 1 else ''}")

    def finish(self):
        from photos import people
        if self.albums_done:
            people.update_for_albums(sorted(self.albums_done))


def start(force=False):
    from photos import people
    albums = people.scanned_albums()
    if not albums:
        return None  # nobody has faces on: nothing to look at, and the models aren't loaded
    engine = load_engine()
    return Step(engine, force, albums) if engine is not None else None
