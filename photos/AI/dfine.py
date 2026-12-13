"""D-FINE object detection on ONNX Runtime, with numpy and Pillow only (no torch, no transformers, no Django).

The model file is a D-FINE checkpoint exported to ONNX (which one: photos/AI/objects.json). It takes one RGB
picture squashed to 640x640 (no letterbox), scaled to 0..1 and not mean/std-normalised, and returns 300 queries:
`logits` (300, classes) and `pred_boxes` (300, 4, centre x/y, width/height as fractions of the picture). What a
label means is the label table's business (photos/AI/objects.py), not this module's.

This follows transformers' RTDetrImageProcessor (resize with PIL bilinear, rescale by 1/255) and its
post_process_object_detection for focal-loss models (sigmoid scores, the best 300 of queries x classes).
"""

import numpy as np
from PIL import Image

INPUT_SIZE = 640
NUM_TOP = 300


def preprocess(image: Image.Image) -> np.ndarray:
    """RGB PIL image -> float32 (1, 3, 640, 640) in 0..1."""
    if image.mode != "RGB":
        image = image.convert("RGB")
    resized = image.resize((INPUT_SIZE, INPUT_SIZE), Image.BILINEAR)
    x = np.asarray(resized, dtype=np.float32) * (1.0 / 255.0)
    return np.ascontiguousarray(x.transpose(2, 0, 1)[None])


def postprocess(logits, boxes, width, height, threshold):
    """One picture's outputs -> [(label, score, (x0, y0, x1, y1) in pixels)], best first."""
    scores = 1.0 / (1.0 + np.exp(-logits.astype(np.float64)))  # (queries, classes)
    num_classes = scores.shape[1]
    flat = scores.ravel()
    k = min(NUM_TOP, flat.size)
    top = np.argpartition(-flat, k - 1)[:k]
    top = top[np.argsort(-flat[top], kind="stable")]
    out = []
    for i in top:
        score = float(flat[i])
        if score < threshold:
            break
        query, label = divmod(int(i), num_classes)
        cx, cy, w, h = (float(v) for v in boxes[query])
        out.append((label, score, ((cx - w / 2) * width, (cy - h / 2) * height,
                                   (cx + w / 2) * width, (cy + h / 2) * height)))
    return out


class Detector:
    """One ONNX Runtime session. `threads` caps the cores it uses (Celery runs several workers side by side)."""

    def __init__(self, path, threads=1):
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = max(1, int(threads))
        opts.inter_op_num_threads = 1
        opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        opts.log_severity_level = 3  # errors only
        self.session = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
        self.input_name = self.session.get_inputs()[0].name
        logits = next(o for o in self.session.get_outputs() if o.name == "logits")
        self.num_classes = logits.shape[-1] if isinstance(logits.shape[-1], int) else None  # None: not in the file

    def detect(self, image: Image.Image, threshold=0.5):
        logits, boxes = self.session.run(["logits", "pred_boxes"], {self.input_name: preprocess(image)})
        return postprocess(logits[0], boxes[0], image.width, image.height, threshold)


def load_image(path, open_image=Image.open) -> Image.Image:
    """Decode for detection: upright (EXIF orientation applied), RGB, and for JPEGs decoded straight at a
    reduced scale (libjpeg's DCT scaling, at least 640x640), since the model sees 640x640 anyway."""
    from PIL import ImageOps

    with open_image(path) as im:
        if im.format == "JPEG":
            im.draft("RGB", (INPUT_SIZE, INPUT_SIZE))
        return ImageOps.exif_transpose(im).convert("RGB")
