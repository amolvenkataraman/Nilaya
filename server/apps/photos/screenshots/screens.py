"""What a screenshot shows: the kind of device whose screen it is (phone, tablet, computer), and the monitors in a
capture of several side by side. Worked out when its thumbnail is made (PhotoFile.gen_thumbnail), from the picture
already decoded for it, and stored (Photo.device, Photo.monitors). Rules and numbers: signals.json."""

import json
from pathlib import Path

import numpy as np
from PIL import ImageFilter

with open(Path(__file__).with_name("signals.json"), encoding="utf-8") as _f:
    _DATA = json.load(_f)
DEVICES = _DATA["devices"]
MONITORS = _DATA["monitors"]
MOBILE_SIDES = frozenset(DEVICES["mobile_sides"])

UNKNOWN, PHONE, TABLET, COMPUTER = "", "phone", "tablet", "computer"  # Photo.device
DEVICES_SHOWN = (PHONE, TABLET, COMPUTER)  # in this order on the Screenshots page


def is_android(software):
    """EXIF Software as Android writes it ("Android ...")."""
    return str(software or "").startswith("Android")


def device(width, height, software=None, monitors=0):
    """The kind of device a capture of width x height (upright) came from: software is its EXIF Software ("Android
    ..." on Android), monitors how many were found in it."""
    if not width or not height:
        return UNKNOWN
    if monitors > 1:
        return COMPUTER
    short, long = min(width, height), max(width, height)
    if is_android(software) or (height > width and short in MOBILE_SIDES):
        return PHONE if long / short >= DEVICES["phone_ratio"] else TABLET
    return COMPUTER


def read_monitors(img, stored=None, size=None):
    """Photo.monitors for a capture: {"boxes": find_monitors, "shown": main_monitor, or `stored`'s (a pick made by
    hand) while there are as many}; None for a capture of one, or one not wider than "min_ratio". `size`: the
    capture's own, when `img` is a smaller copy of it."""
    size = size or img.size
    if img.width / img.height <= MONITORS["min_ratio"]:
        return None
    small = img.copy()
    small.thumbnail((2400, 2400))  # plenty to find monitor edges by, and quick
    boxes = find_monitors(small, size)
    if not boxes:
        return None
    stored = stored or {}
    shown = stored.get("shown") if len(stored.get("boxes") or []) == len(boxes) else None
    return {"boxes": boxes, "shown": main_monitor(small, boxes) if shown is None else shown}


def _is_screen(width, height, slack):
    """Whether something this big, in the capture's own pixels, can be a whole monitor: at least "min_screen", either
    way round, in one of the "screen_shapes" give or take `slack`."""
    short, long = sorted((width, height))
    least_short, least_long = MONITORS["min_screen"]
    return (short >= least_short * 0.99 and long >= least_long * 0.99  # found by a smaller copy: a pixel or two off
            and any(abs(long / short / shape - 1) <= slack for shape in MONITORS["screen_shapes"]))


def find_monitors(img, size=None):
    """The monitors in a capture of several side by side: [x, y, w, h] each, in 1/10000ths of the picture, left to
    right; [] for a capture of one.
    Where monitors differ in size or sit offset, the capture's bounding box has empty (transparent or black) bands
    above or below some of them: a new monitor starts where those bands change. Same-size monitors side by side
    leave no band; a run still wider than "split_ratio" is split into equal parts of about "screen_ratio".
    Every one of them has to be the size and shape of a screen (_is_screen), in the pixels of `size` (the capture's
    own, when `img` is a smaller copy). Dark parts of a picture look like those bands too, so a part of a screen, such
    as a wide table, is never taken for several monitors."""
    w, h = img.size
    scale = (size or img.size)[0] / w
    a = np.asarray(img.convert("RGBA"))
    filled = (a[..., 3] > 0) & (a[..., :3].max(axis=2) >= 6)
    has = filled.any(axis=0)
    top = np.where(has, filled.argmax(axis=0), h)
    bottom = np.where(has, h - filled[::-1].argmax(axis=0), 0)
    jump, narrow = h * MONITORS["jump"], w * MONITORS["min_width"]
    changed = (np.abs(np.diff(top)) > jump) | (np.abs(np.diff(bottom)) > jump)
    cuts = [0]
    for x in np.nonzero(changed)[0] + 1:
        if x - cuts[-1] > narrow:
            cuts.append(int(x))
        else:
            cuts[-1] = int(x)  # an edge column (smoothing) belongs to the next monitor
    if w - cuts[-1] <= narrow and len(cuts) > 1:
        cuts.pop()
    cuts.append(w)

    def screens_in(x0, x1, y0, y1):
        """The monitors side by side in this part of the capture; [] if they wouldn't be screens."""
        ratio = (x1 - x0) / (y1 - y0)
        n = max(1, round(ratio / MONITORS["screen_ratio"])) if ratio > MONITORS["split_ratio"] else 1
        slack = MONITORS["edge_slack" if n == 1 else "split_slack"]
        if not _is_screen((x1 - x0) / n * scale, (y1 - y0) * scale, slack):
            return []
        edges = [x0 + (x1 - x0) * i // n for i in range(n + 1)]
        return [[a, y0, b - a, y1 - y0] for a, b in zip(edges, edges[1:])]

    boxes = []
    for x0, x1 in zip(cuts, cuts[1:]):
        rows = np.nonzero(filled[:, x0:x1].mean(axis=1) > 0.5)[0]  # rows most of the run fills
        if not len(rows):
            continue
        # The full height too: a black part of what a monitor shows isn't the end of it.
        found = screens_in(x0, x1, int(rows[0]), int(rows[-1]) + 1) or screens_in(x0, x1, 0, h)
        if not found:  # cut in the middle of a screen, by something dark on it
            boxes = screens_in(0, w, 0, h)
            break
        boxes += found
    if len(boxes) < 2:
        return []
    return [[round(x * 10000 / w), round(y * 10000 / h), round(bw * 10000 / w), round(bh * 10000 / h)]
            for x, y, bw, bh in boxes]


def main_monitor(img, boxes):
    """Which of the boxes (find_monitors) to show first: the biggest; of those near it in size, the busiest (a game
    or a page before a bare desktop)."""
    w, h = img.size
    px = [(x * w // 10000, y * h // 10000, (x + bw) * w // 10000, (y + bh) * h // 10000) for x, y, bw, bh in boxes]
    areas = [(r - left) * (b - t) for left, t, r, b in px]
    near = [i for i, area in enumerate(areas) if area >= max(areas) * MONITORS["near"]]
    if len(near) == 1:
        return near[0]
    gray = img.convert("L")

    def busy(i):
        edges = np.asarray(gray.crop(px[i]).filter(ImageFilter.FIND_EDGES), dtype=np.float32)
        return float(edges.mean())

    return max(near, key=busy)
