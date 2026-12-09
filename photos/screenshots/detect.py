"""Telling a screenshot from a photo, and reading what its name says (when it was taken, in which app). No model and
no decoding: the cheapest signal is tried first, and most files are settled before their pixels could matter.

1. The path (no reading at all): a screenshot folder anywhere in it (sync apps keep the phone's Pictures/Screenshots)
   or a screenshot name (Android, Samsung, Pixel, GNOME, KDE, Windows, macOS, localised ones). Strong.
2. Only for JPEG and PNG: the file's header and EXIF main block, as Pillow reads them on opening (it decodes nothing
   until asked; a PNG's EXIF is read only when it comes before the pixels, so a PNG is never decoded for it):
   - Android's EXIF without a camera (Software "Android ...", no Make/Model; camera photos always carry them): strong;
   - a camera's Make/Model: a photo, whatever else;
   - a PNG the size of a known screen (or of one of this owner's screenshots), or a very tall one (a scrolling
     capture): medium.
   No EXIF at all is never used alone (app-made share images, chat downloads and edited exports have none either).

Only a strong signal moves a file; a medium one puts the photo on the review list (photos.screenshots.ingest).
`by_facts` is the one rule, fed from the file at ingest (`classify`) and from the database by Maintenance's "Find
screenshots" (photos.screenshots.moves), so the two can't disagree. Patterns and sizes: signals.json."""

import datetime
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from photos import imaging

with open(Path(__file__).with_name("signals.json"), encoding="utf-8") as _f:
    _DATA = json.load(_f)

_FOLDER = re.compile(_DATA["folder"], re.I)
_NAME = re.compile(_DATA["name"], re.I)
_COMPUTERS = [(re.compile(pattern, re.I), device) for pattern, device in _DATA["computers"]]
_DATES = [re.compile(pattern) for pattern in _DATA["dates"]]
SCREEN_SIZES = frozenset(map(tuple, _DATA["screen_sizes"]))
TALL = _DATA["tall"]
# The formats whose header is worth reading: phones save screenshots as PNG, Samsung as JPEG.
_READ = {"jpg", "jpeg", "png"}
_MAKE, _MODEL, _SOFTWARE = 0x010F, 0x0110, 0x0131

STRONG, MEDIUM = "strong", "medium"


@dataclass(frozen=True)
class Signal:
    strength: str | None  # STRONG, MEDIUM or None
    reason: str = ""

    @property
    def strong(self):
        return self.strength == STRONG

    @property
    def medium(self):
        return self.strength == MEDIUM


NONE = Signal(None)


def by_path(relpath):
    """The signal from a file's path inside Ingest alone (no reading): a screenshot folder or name."""
    if _NAME.match(os.path.basename(relpath)):
        return Signal(STRONG, "name")
    if _FOLDER.search(os.path.dirname(relpath)):
        return Signal(STRONG, "folder")
    return NONE


def by_facts(png, width, height, camera, software, known_sizes=frozenset()):
    """The signal from what a file holds: whether it is a PNG, its size, whether EXIF names a camera, and EXIF's
    Software. Strong for Android's camera-less EXIF; medium for a screen-sized or very tall PNG."""
    if camera:
        return NONE
    if str(software or "").startswith("Android"):
        return Signal(STRONG, "android exif")
    if not png or not width or not height:
        return NONE
    if (width, height) in SCREEN_SIZES or (height, width) in SCREEN_SIZES or (width, height) in known_sizes:
        return Signal(MEDIUM, "screen-sized png")
    if height / width > TALL:
        return Signal(MEDIUM, "tall png")
    return NONE


def read_facts(path):
    """by_facts' arguments but known_sizes, from the file's header and EXIF main block only, or None when it can't
    be read. Opening reads the header (and a JPEG's EXIF segment); nothing is decoded."""
    try:
        with imaging.open_image(path) as img:
            tags = Image.Exif()
            if img.info.get("exif"):
                tags.load(img.info["exif"])  # the main block only: sub-blocks are parsed when asked for
            return (img.format == "PNG", *img.size, tags.get(_MAKE) or tags.get(_MODEL), tags.get(_SOFTWARE))
    except Exception:
        return None


def classify(path, relpath, known_sizes=frozenset()):
    """A file's signal, cheapest first: its path; then, for a JPEG or PNG, its header (by_facts)."""
    signal = by_path(relpath)
    if signal.strength or relpath.rsplit(".", 1)[-1].lower() not in _READ:
        return signal
    facts = read_facts(path)
    return by_facts(*facts, known_sizes) if facts else NONE


# ---------------------------------------------------------------- names

def _match_date(name):
    """(datetime, end of the match) of the first date pattern in a file name, or (None, 0)."""
    for pattern in _DATES:
        m = pattern.search(name)
        if not m:
            continue
        y, mo, d, h, mi, *rest = m.groups()
        sec = next((int(g) for g in rest if g and g.isdigit()), 0)
        ampm = next((g.upper() for g in rest if g and g.isalpha()), None)
        h = int(h)
        if ampm == "PM" and h < 12:
            h += 12
        elif ampm == "AM" and h == 12:
            h = 0
        try:
            return datetime.datetime(int(y), int(mo), int(d), h, int(mi), sec), m.end()
        except ValueError:
            continue
    return None, 0


def computer_from_name(name):
    """"Mac", "Linux PC" or "Windows PC" when the name is that system's screenshot name, else None."""
    return next((device for pattern, device in _COMPUTERS if pattern.match(name)), None)


def date_from_name(name):
    """When a screenshot was taken, by its name, as naive local wall time (what ingest stores); None when the
    name has no date. Desktop screenshots carry no EXIF, and a plain copy loses the mtime: the name is all."""
    return _match_date(os.path.splitext(name)[0])[0]


def app_from_name(name):
    """The app a phone put in a screenshot's name, after its date: Samsung "Screenshot_20260806_144414_One UI
    Home.jpg" gives "One UI Home"; "Screenshot_2024-01-02-10-11-12-345_com.android.chrome" gives the package."""
    stem = os.path.splitext(name)[0]
    when, end = _match_date(stem)
    if when is None:
        return ""
    rest = re.sub(r"^[-_]\d{1,3}(?=_|$)", "", stem[end:])  # Xiaomi's milliseconds
    m = re.match(r"^_([^\d].{0,63})$", rest)
    return m.group(1).strip() if m else ""
