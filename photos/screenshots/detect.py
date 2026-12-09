"""Telling a screenshot from a photo, and reading what its name says (when it was taken, in which app).

Signals, strongest first (plans/screenshots-research.md §1.3):
- strong: a screenshot folder anywhere in the path (sync apps keep the phone's Pictures/Screenshots), a screenshot
  name (Android, Samsung, Pixel, GNOME, KDE, Windows, macOS, localised ones), or Android's EXIF without a camera
  (Software "Android ..." and no Make/Model: camera photos always carry Make/Model);
- medium: a PNG without camera EXIF the size of a known screen (or of one of this owner's screenshots), or a very
  tall one (a scrolling capture);
- weak, never used alone: no EXIF at all (app-made share images, chat downloads and edited exports have none too).

Only a strong signal moves a file; a medium one puts the photo on the review list (photos.screenshots.ingest)."""

import datetime
import os
import re
from dataclasses import dataclass

from photos import imaging

STRONG, MEDIUM = "strong", "medium"

# Folders screenshots and screen recordings are saved in, on every platform (any level of the path).
_FOLDER = re.compile(r"(^|/)(screenshots?|screen ?shots?|screen[ _]?record(ings?)?|screencasts?|captures)(/|$)", re.I)
# Names: English, and the localised macOS/GNOME/Windows ones seen most ("Capture d'écran", "Bildschirmfoto", ...).
_NAME = re.compile(r"^(screenshot|screen[ _]shot|screen[ _]?recording|screencast|capture[ _]d.(é|e)cran|"
                   r"bildschirmfoto|schermafbeelding|captura[ _]de[ _]pantalla|istantanea[ _]schermo|zrzut[ _]ekranu)",
                   re.I)
SCREEN_RECORDING = re.compile(r"^screen[ _]?recording", re.I)

# Common phone, tablet and desktop screen sizes (portrait for phones). A PNG of exactly this size with no camera
# EXIF is likely, not certainly, a screenshot: wallpapers and exported images share them.
SCREEN_SIZES = {
    (1080, 2400), (1080, 2340), (1080, 2460), (1080, 2316), (1080, 2300), (1080, 2280), (1080, 2220), (1080, 1920),
    (1440, 3120), (1440, 3200), (1440, 3088), (1440, 2960), (720, 1600), (720, 1520), (750, 1334), (828, 1792),
    (1170, 2532), (1179, 2556), (1284, 2778), (1290, 2796), (1242, 2688), (1125, 2436), (1206, 2622), (1320, 2868),
    (1366, 768), (1280, 800), (1440, 900), (1536, 864), (1600, 900), (1680, 1050), (1920, 1080), (1920, 1200),
    (2560, 1440), (2560, 1600), (2880, 1800), (3024, 1964), (3456, 2234), (3840, 2160),
}
TALL = 2.5  # height over width: a scrolling capture (phones are ~2.1-2.3)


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
    name = os.path.basename(relpath)
    if _NAME.match(name):
        return Signal(STRONG, "name")
    if _FOLDER.search(os.path.dirname(relpath)):
        return Signal(STRONG, "folder")
    return NONE


def by_content(path, known_sizes=frozenset()):
    """The signal from the file itself: Android's camera-less EXIF (strong), or a PNG of a screen's size or a very
    tall one without camera EXIF (medium). Videos and unreadable files give none."""
    try:
        with imaging.open_image(path) as img:
            fmt, size = img.format, img.size
            exif = imaging.exif(img)
    except Exception:
        return NONE
    software = str(exif.get(0x0131) or "")
    camera = exif.get(0x010F) or exif.get(0x0110)  # Make, Model
    if software.startswith("Android") and not camera:
        return Signal(STRONG, "android exif")
    if camera or fmt not in ("PNG", "WEBP"):
        return NONE
    w, h = size
    if (w, h) in SCREEN_SIZES or (h, w) in SCREEN_SIZES or (w, h) in known_sizes:
        return Signal(MEDIUM, "screen-sized png")
    if w and h / w > TALL:
        return Signal(MEDIUM, "tall png")
    return NONE


def classify(path, relpath, known_sizes=frozenset()):
    """by_path, else by_content."""
    signal = by_path(relpath)
    return signal if signal.strength else by_content(path, known_sizes)


# ---------------------------------------------------------------- names

# macOS: "Screenshot 2024-08-04 at 11.32.56 PM", "Screen Shot 2019-09-19 at 11.29.34 AM" (_ after a download)
_MAC = re.compile(r"(\d{4})-(\d\d)-(\d\d)[ _]at[ _](\d{1,2})\.(\d\d)\.(\d\d)(?:[ _\u202f]?([AaPp][Mm]))?")
# Each gives year, month, day, hour, minute and maybe second (the first is _MAC, which adds AM/PM).
_DATES = (
    _MAC,
    # GNOME "Screenshot from 2024-08-13 16-42-57"; Xiaomi "Screenshot_2024-01-02-10-11-12-345"
    re.compile(r"(\d{4})-(\d\d)-(\d\d)[ _-](\d\d)-(\d\d)-(\d\d)"),
    # Windows 11 "Screenshot 2023-07-28 210831"
    re.compile(r"(\d{4})-(\d\d)-(\d\d)[ _](\d\d)(\d\d)(\d\d)"),
    # Android/Pixel/Moto "Screenshot_20250409-014028", Samsung/KDE "Screenshot_20260806_144414", Steam "20241204101112_1"
    re.compile(r"(?<!\d)(\d{4})(\d\d)(\d\d)[-_]?(\d\d)(\d\d)(\d\d)(?!\d)"),
    # Flameshot "2024-12-04_10-11" (no seconds)
    re.compile(r"(\d{4})-(\d\d)-(\d\d)_(\d\d)-(\d\d)(?![-\d])"),
)


def _match_date(name):
    """(datetime, end of the match) of the first date pattern in a file name, or (None, 0)."""
    for pattern in _DATES:
        m = pattern.search(name)
        if not m:
            continue
        groups, ampm = m.groups(), None
        if pattern is _MAC:
            *groups, ampm = groups
        y, mo, d, h, mi, *sec = (int(g) for g in groups)
        if ampm and ampm.upper() == "PM" and h < 12:
            h += 12
        elif ampm and ampm.upper() == "AM" and h == 12:
            h = 0
        try:
            return datetime.datetime(y, mo, d, h, mi, sec[0] if sec else 0), m.end()
        except ValueError:
            continue
    return None, 0


# Computers' own screenshot names (macOS, GNOME, Windows 11): a file named so was taken on a computer, whatever
# library it turned up in (photos.screenshots.ingest device_from).
_COMPUTERS = (
    (re.compile(r"^(screenshot|screen[ _]shot)[ _]\d{4}-\d\d-\d\d[ _]at[ _]", re.I), "Mac"),
    (re.compile(r"^screenshot from \d{4}-\d\d-\d\d", re.I), "Linux PC"),
    (re.compile(r"^screenshot \d{4}-\d\d-\d\d \d{6}", re.I), "Windows PC"),
)


def computer_from_name(name):
    """"Mac", "Linux PC" or "Windows PC" when the name is that system's screenshot name, else None."""
    return next((label for pattern, label in _COMPUTERS if pattern.match(name)), None)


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
