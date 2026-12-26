"""What a photo's file holds, and the one thumbnail made from it: the kinds of file ingest takes, when a photo or
video was taken, where (GPS), the camera details (EXIF), sizes. Photo gets the methods from PhotoFile; ingest
(photos/ingest.py) reads dates with `_extract_date_taken`."""

import datetime
import functools
import logging
import math
import os
import re
import zoneinfo

import exiftool
from django.utils import timezone

from apps.photos import imaging

logger = logging.getLogger(__name__)

PHOTO_EXTENSIONS = {"jpg", "jpeg", "png", "gif", "heic", "heif", "hif", "webp", "avif", "tif", "tiff"}
VIDEO_EXTENSIONS = {"mp4", "mpg", "m4v", "mov", "mod", "avi", "3gp", "mkv"}
RAW_EXTENSIONS = imaging.RAW_EXTENSIONS


def _extension(path):
    return path.rsplit(".", 1)[-1].lower() if "." in os.path.basename(path) else ""


# The camera details the API shows, by their field name, and the EXIF tag each is read from.
EXIF_FIELDS = {
    "exposure": "ExposureTime", "fnumber": "FNumber", "isospeed": "ISOSpeedRatings", "shutterspeed": "ShutterSpeedValue",
    "aperture": "ApertureValue", "flash": "Flash", "focallength": "FocalLength",
}
# Tags not kept in Photo.exif: columns of their own (make, model, GPS), offsets into the file, binary blobs.
EXIF_SKIP = frozenset({"Make", "Model", "GPSInfo", "ExifOffset", "InteropOffset", "MakerNote", "UserComment",
                       "PrintImageMatching", "JPEGInterchangeFormat", "JPEGInterchangeFormatLength"})
EXIF_MAX_TEXT = 256  # longer values are file data, not details


def read_gps(path, img=None):
    """(latitude, longitude, altitude or None) of a photo file, or None, from its EXIF GPS block (imaging.gps)."""
    try:
        if img is not None:
            return imaging.gps(img)
        with imaging.open_image(path) as opened:
            return imaging.gps(opened)
    except Exception:
        return None


def read_exiftool(path, *only):
    """{"Group:Tag": value} of what exiftool reads in a file (numbers as numbers: -n), or None when it can't. `only`:
    exiftool's own arguments, to read just some tags (written in code, never from a file or a request).
    PyExifTool hands exiftool its arguments one per line, so a line break in a file name would start new arguments of
    the name's choosing (-if runs Perl): such names are refused. Only absolute paths, so a name can't start with -."""
    if "\n" in path or "\r" in path or not os.path.isabs(path):
        logger.warning("Not reading %r with exiftool: line break in the name, or not an absolute path", path)
        return None
    try:
        with exiftool.ExifToolHelper() as et:
            return et.get_metadata(path, params=list(only) or None)[0]
    except Exception as exc:  # exiftool missing, or a file it can't read
        logger.info("exiftool couldn't read %s: %s", path, exc)
        return None


def exif_tags(exif, clean):
    """{tag name: text} of a photo's plain EXIF values (Pillow's tag names); binary and nested values left out."""
    tags = {}
    for name, value in exif.items():
        if not isinstance(name, str) or name in EXIF_SKIP or isinstance(value, (bytes, dict)):
            continue
        text = clean(value)
        if text and len(text) <= EXIF_MAX_TEXT:
            tags[name] = text
    return tags


# ---------------------------------------------------------------- dates

_EXIF_TIME = re.compile(r"(\d{4}):(\d\d):(\d\d) (\d\d):(\d\d):(\d\d)(?:\.\d+)?\s*(Z|[+-]\d\d:?\d\d)?")

# exiftool's dates, best first; True for those in UTC (QuickTime's own, by its spec).
EXIFTOOL_DATES = (
    ("QuickTime:CreationDate", False),  # iPhones (Keys): local time with its offset
    ("XML:CreationDateValue", False),   # Sony clips: local time with its offset
    ("EXIF:DateTimeOriginal", False),   # RAWs, and photos Pillow found no date in
    ("EXIF:CreateDate", False),
    ("XMP:DateTimeOriginal", False),
    ("XMP:DateCreated", False),
    ("QuickTime:CreateDate", True),     # other MP4/MOV (Android, GoPro, DJI)
    ("QuickTime:MediaCreateDate", True),
)


@functools.lru_cache(maxsize=1)
def _zone_cities():
    """[(latitude, longitude, zone)] of the time zone database's own table: one city for each zone."""
    from importlib.resources import files

    from nilaya.users.preferences import valid_zone

    def degrees(text):  # "+3539" or "-0751130": degrees and minutes, maybe seconds
        sign, digits = (-1 if text[0] == "-" else 1), text[1:]
        seconds = digits[-2:] if len(digits) > 5 else "0"
        digits = digits[:-2] if len(digits) > 5 else digits
        return sign * (int(digits[:-2]) + int(digits[-2:]) / 60 + int(seconds) / 3600)
    rows = files("tzdata").joinpath("zoneinfo", "zone.tab").read_text().splitlines()
    cities = []
    for _, point, zone, *_ in (row.split("\t") for row in rows if row and not row.startswith("#")):
        lat, lon = re.match(r"([+-]\d+)([+-]\d+)", point).groups()
        if valid_zone(zone):
            cities.append((degrees(lat), degrees(lon), zone))
    return cities


def zone_near(lat, lon):
    """The time zone at a point, as the nearest zone's city has it: right nearly everywhere people live, and at worst
    an hour out close to a border between two."""
    def distance(city):
        east = math.radians((city[1] - lon + 180) % 360 - 180)
        a, b = math.radians(lat), math.radians(city[0])
        return -(math.sin(a) * math.sin(b) + math.cos(a) * math.cos(b) * math.cos(east))
    return zoneinfo.ZoneInfo(min(_zone_cities(), key=distance)[2])


def _where(meta):
    """The time zone of the place in a video's exiftool tags; None when it has none."""
    for group in ("Composite", "QuickTime", "Keys", "EXIF"):
        lat, lon = meta.get(f"{group}:GPSLatitude"), meta.get(f"{group}:GPSLongitude")
        if isinstance(lat, (int, float)) and isinstance(lon, (int, float)) and lat and lon:  # 0: broken GPS
            return zone_near(lat, lon)
    return None


def _exif_time(value, utc=False, zone=None):
    """Naive local wall time from an EXIF or QuickTime date ("2024:05:06 07:08:09", maybe with fractions and an
    offset), or None for none or a blank one ("0000:00:00 00:00:00"). Photos' EXIF dates are the wall time where
    they were taken, and ingest stores them as such in TIME_ZONE; a date with an offset keeps its wall time likewise.
    A UTC one (`utc` and no offset, or Z) is turned into the wall time in `zone`, the place's time zone (zone_near), or
    into the server's local time when the place isn't known."""
    m = _EXIF_TIME.match(str(value or "").strip())
    if not m:
        return None
    try:
        dt = datetime.datetime(*map(int, m.groups()[:6]))
    except ValueError:  # zero month or day
        return None
    if m.group(7) == "Z" or (utc and not m.group(7)):
        dt = timezone.localtime(dt.replace(tzinfo=datetime.timezone.utc), zone).replace(tzinfo=None)
    return dt


def exiftool_date(meta, zone):
    """The first of EXIFTOOL_DATES in a file's exiftool tags, as naive wall time (_exif_time)."""
    return next(filter(None, (_exif_time(meta.get(tag), utc, zone) for tag, utc in EXIFTOOL_DATES)), None)


def _pillow_date(filepath):
    try:
        with imaging.open_image(filepath) as img:  # any format, HEIF included (photos/imaging.py)
            exif = imaging.exif(img)
    except Exception:
        return None
    # DateTimeOriginal, DateTime, DateTimeDigitized
    return next(filter(None, (_exif_time(exif.get(tag)) for tag in (36867, 306, 36868))), None)


_NAME_TIME = re.compile(r"(\d{8})_(\d{6})")
_WHATSAPP = re.compile(r"^(?:IMG|VID)-(\d{8})-WA(\d+)", re.I)


def _name_date(filepath, zone=None):
    """When it was taken by its file name, as naive local wall time, or None. Chat apps take the EXIF out of what they
    send, and a copy loses the modification time: then the name is all there is. Cameras' YYYYMMDD_HHMMSS (a Pixel's
    PXL_ is in UTC, told in `zone`, the place's, or the server's); WhatsApp's IMG-20240622-WA0012, a day and a number:
    from noon, one second each, which keeps their order; and the names screenshots have
    (photos/screenshots/signals.json), as Signal, Telegram and WhatsApp on a computer write them too."""
    from apps.photos.screenshots import detect  # it imports this module

    name = os.path.basename(filepath)
    try:
        if m := _WHATSAPP.match(name):
            noon = datetime.datetime.strptime(m.group(1), "%Y%m%d") + datetime.timedelta(hours=12)
            return noon + datetime.timedelta(seconds=min(int(m.group(2)), 9999))
        if m := _NAME_TIME.search(name):
            dt = datetime.datetime.strptime("".join(m.groups()), "%Y%m%d%H%M%S")
            return _exif_time(f"{dt:%Y:%m:%d %H:%M:%S}", utc=True, zone=zone) if name.startswith("PXL_") else dt
    except ValueError:  # digits that aren't a date
        pass
    dt = detect.date_from_name(filepath)
    # Any other run of digits can look like a date: only one when there were digital photos, and not to come.
    return dt if dt and 1990 <= dt.year and dt < datetime.datetime.now() + datetime.timedelta(days=1) else None


def _extract_date_taken(filepath) -> datetime.datetime:
    """When a photo or video was taken, as naive local wall time (_exif_time): Pillow's EXIF for photos, then
    exiftool (videos, RAWs, photos without an EXIF date), then its name (_name_date), then the file's modification
    time."""
    dt = None if _extension(filepath) in VIDEO_EXTENSIONS | RAW_EXTENSIONS else _pillow_date(filepath)
    if dt is None:
        meta = read_exiftool(filepath) or {}
        dt = exiftool_date(meta, _where(meta)) or _name_date(filepath, _where(meta))
    if dt is None:
        try:
            dt = datetime.datetime.fromtimestamp(os.path.getmtime(filepath))
        except OSError:
            dt = datetime.datetime.now()
    return dt


def make_naive(dt):
    """Naive local time, as _extract_date_taken gives: stored dates come back from the database in UTC."""
    if dt is None:
        return None
    if dt.tzinfo is not None:
        return timezone.localtime(dt).replace(tzinfo=None)
    return dt


# ---------------------------------------------------------------- thumbnails

def generate_video_thumbnail(video_path, thumb_path, box):
    import cv2
    from PIL import Image

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened(): raise FileNotFoundError
    # Newer OpenCV builds rotate frames automatically; turn that off so the explicit
    # rotation below is applied exactly once on every version (else: sideways thumbnails).
    cap.set(cv2.CAP_PROP_ORIENTATION_AUTO, 0)

    ret, frame = cap.read()  # the first frame
    if not ret: raise FileNotFoundError

    # Get video duration
    fps = cap.get(cv2.CAP_PROP_FPS)
    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    rotation = int(cap.get(cv2.CAP_PROP_ORIENTATION_META))
    duration = int(frame_count / fps) if fps > 0 else 0

    cap.release()

    # Convert to RGB (PIL format)
    frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

    if rotation == 90:
        frame = cv2.rotate(frame, cv2.ROTATE_90_CLOCKWISE)
    elif rotation == 180:
        frame = cv2.rotate(frame, cv2.ROTATE_180)
    elif rotation == 270:
        frame = cv2.rotate(frame, cv2.ROTATE_90_COUNTERCLOCKWISE)

    height, width = frame.shape[:2]  # numpy shape is (rows, cols, channels)

    img = Image.fromarray(frame)

    img.thumbnail(box, Image.Resampling.LANCZOS)
    img.save(thumb_path, "WEBP", quality=85)

    return width, height, duration, fps


class PhotoFile:
    """Photo's reading of its file (metadata) and making of its thumbnail; photos/models.py has the rest."""

    def refresh_gps_data(self):
        try:
            found = read_gps(self.get_filepath())
            if found:
                self.latitude, self.longitude, altitude = found
                if altitude is not None:
                    self.altitude = altitude
                self.refresh_city_data()
            self.save_fields(["latitude", "longitude", "altitude"])
        except Exception: pass

    def update_info_exiftool(self, orig=False, update_location=True):
        metadata = read_exiftool(self.library.path + (self.orig_filepath if orig else self.filepath))
        if metadata is None:
            return
        for field, tag in (("camera_make", "QuickTime:AndroidManufacturer"), ("camera_model", "QuickTime:AndroidModel"),
                           ("mimetype", "File:MIMEType"), ("megapixels", "Composite:Megapixels")):
            if tag in metadata:
                setattr(self, field, metadata[tag])
        try:
            self.bitrate = metadata["Composite:AvgBitrate"]
        except KeyError:
            try:
                self.bitrate = metadata["MPEG:VideoBitrate"] + metadata["MPEG:AudioBitrate"]
            except KeyError: pass

        if update_location and "Composite:GPSLatitude" in metadata and "Composite:GPSLongitude" in metadata:
            self.latitude, self.longitude = metadata["Composite:GPSLatitude"], metadata["Composite:GPSLongitude"]
            self.altitude = metadata.get("Composite:GPSAltitude", self.altitude)
            self.refresh_city_data()

        self.save_fields(["camera_make", "camera_model", "mimetype", "megapixels", "bitrate",
                          "latitude", "longitude", "altitude"])

        if self.orig_filepath and not orig:
            self.update_info_exiftool(True, update_location)

    def update_file_sizes(self):
        """Calculate and store size_kb (main file) and size_total_kb (main + orig + raw + Live Photo clip)."""
        try:
            sz = os.path.getsize(self.get_filepath())
        except OSError:
            return
        self.size_kb = int(sz / 1024)
        for rel in (self.orig_filepath, self.raw_filepath, self.live_filepath):
            if rel:
                try:
                    sz += os.path.getsize(os.path.join(self.library.path, rel))
                except OSError:
                    pass
        self.size_total_kb = int(sz / 1024)

    def update_info_photo(self):
        """Extract dimensions, megapixels, GPS data, and EXIF tags for photo files using Pillow."""
        from PIL import UnidentifiedImageError
        from PIL.ExifTags import TAGS

        f = self.get_filepath()
        try:
            with imaging.open_image(f) as img:
                self.width, self.height = img.size
                # EXIF orientations 5-8 mean the camera stored the image rotated 90 degrees:
                # record the size as displayed (the thumbnail is already exif_transpose'd).
                if (img.getexif() or {}).get(0x0112, 1) in (5, 6, 7, 8):
                    self.width, self.height = self.height, self.width
                self.calculate_megapixels()

                found = read_gps(f, img)
                if found:
                    self.latitude, self.longitude, altitude = found
                    if altitude is not None:
                        self.altitude = altitude

                self.orientation = 1

                try:
                    exif = imaging.exif(img)
                    if exif is not None:
                        exif = {TAGS.get(key, key): value for key, value in exif.items()}

                        def _clean_str(val):
                            if isinstance(val, str):
                                return val.replace('\0', '')
                            return str(val) if val is not None else None

                        if 'Make' in exif:
                            self.camera_make = _clean_str(exif['Make'])
                        if 'Model' in exif:
                            self.camera_model = _clean_str(exif['Model'])
                        self.exif = exif_tags(exif, _clean_str)
                        if exif.get('Orientation') in range(1, 9):  # 1-8; anything else is a broken tag: stays 1
                            self.orientation = exif['Orientation']
                except (AttributeError, TypeError, KeyError): pass
        except (UnidentifiedImageError, OSError): pass

    def update_info_raw(self):
        """A RAW file that is the photo itself (no JPEG came with it): its details, read by exiftool."""
        meta = read_exiftool(self.get_filepath())
        if meta is None:
            return
        self.camera_make, self.camera_model = meta.get("EXIF:Make"), meta.get("EXIF:Model")
        self.mimetype = meta.get("File:MIMEType")
        self.orientation = 1  # shown upright already (imaging.open_image)
        # The sensor's picture, not the preview's: Composite:ImageSize is the RAW's own.
        try:
            self.width, self.height = (int(n) for n in str(meta["Composite:ImageSize"]).split())
        except (KeyError, ValueError):
            pass
        else:
            if meta.get("EXIF:Orientation") in (5, 6, 7, 8):
                self.width, self.height = self.height, self.width
            self.calculate_megapixels()
        if "Composite:GPSLatitude" in meta and "Composite:GPSLongitude" in meta:
            self.latitude, self.longitude = meta["Composite:GPSLatitude"], meta["Composite:GPSLongitude"]
            self.altitude = meta.get("Composite:GPSAltitude", self.altitude)
        names = {"ISO": "ISOSpeedRatings"}  # exiftool's name for the tag Pillow (and EXIF_FIELDS) calls this
        self.exif = exif_tags({names.get(tag, tag): value for key, value in meta.items()
                               for group, _, tag in [key.partition(":")] if group == "EXIF"}, str)

    # What update_all_metadata may change: saved by name, so an edit made meanwhile (location, hidden) stays.
    METADATA_FIELDS = ["size_kb", "size_total_kb", "width", "height", "megapixels", "latitude", "longitude", "altitude",
                       "orientation", "camera_make", "camera_model", "exif", "mimetype", "bitrate", "md5_hash"]

    def update_all_metadata(self, orig=False, update_location=True):
        """Extract and save file size, EXIF/video metadata, GPS, city location info, and MD5 hash."""
        self.update_file_sizes()
        if self.video:
            self.update_info_exiftool(orig=orig, update_location=update_location)
        elif _extension(self.filepath) in RAW_EXTENSIONS:
            self.update_info_raw()
        else:
            self.update_info_photo()

        self.refresh_city_data()  # nothing to name without coordinates

        try:
            from apps.photos.AI.duplicates import md5_hash
            self.md5_hash = md5_hash(self.get_filepath())
        except Exception: pass

        self.save_fields(self.METADATA_FIELDS)

    def gen_thumbnail(self, only_get_dims=False):
        from PIL import Image, ImageOps, UnidentifiedImageError

        from apps.photos.models import SCREENSHOT
        from apps.photos.screenshots import detect, screens

        thumb_path = self.get_thumb_filepath()
        fields = ["thumb_version", "thumbnail_width", "thumbnail_height", "colour"]
        try:
            if not only_get_dims:
                # A new install has no thumbnail folder until the first one is made ([paths] private).
                os.makedirs(os.path.dirname(thumb_path), exist_ok=True)
                if os.path.exists(thumb_path):
                    self.thumb_version = (self.thumb_version or 0) + 1  # a new URL for the new thumbnail
                screenshot = self.kind == SCREENSHOT
                # Its first thumbnail as a screenshot (new, or moved from photos): the app its name gives. Not on
                # later ones (device set by then), so an app taken off by hand stays off.
                if screenshot and not self.device:
                    self.app = self.app or detect.app_from_name(self.filepath)
                monitors = 0
                if not self.video:
                    with imaging.open_image(self.get_filepath()) as original:
                        # JPEGs decode straight at 1/2-1/8 of their size: a 200 MP shot is 600 MB in full.
                        full = original.size
                        original.draft(None, (1000, 1000))
                        imaging.load(original)  # what there is of a cut-off photo
                        img = ImageOps.exif_transpose(original)
                        if img.mode.startswith("I;16"):  # a 16-bit scan
                            img = imaging.flat(img)
                        if screenshot:
                            # In the file's own pixels: a big JPEG is decoded smaller.
                            size = full if (img.width > img.height) == (full[0] > full[1]) else full[::-1]
                            self.monitors = screens.read_monitors(img, self.monitors, size)
                            monitors = len(self.monitors["boxes"]) if self.monitors else 0
                        img.thumbnail(self.thumbnail_box(monitors), Image.Resampling.LANCZOS)
                        img.save(thumb_path, "WEBP", quality=85)

                else:
                    self.width, self.height, self.duration_s, self.framerate = generate_video_thumbnail(
                        self.get_filepath(), thumb_path, self.thumbnail_box())
                    fields += ["width", "height", "duration_s", "framerate"]
                if screenshot:
                    software = (self.exif or {}).get("Software")
                    self.device = screens.device(self.width, self.height, software, monitors)
                    fields += ["app", "device", "monitors"]

            # Open the saved thumbnail and get dimensions
            with Image.open(thumb_path, formats=["WEBP"]) as thumb:
                self.thumbnail_width = thumb.size[0]
                self.thumbnail_height = thumb.size[1]

                # Get dominant color
                dominant_color = thumb.resize((1, 1)).getpixel((0, 0))  # average colour
            self.colour = '#{:02x}{:02x}{:02x}'.format(*dominant_color)

            self.save_fields(fields)
            self.regen_hashes()

        except (FileNotFoundError, UnidentifiedImageError, OSError) as exc:
            logger.warning("No thumbnail for photo %s (%s): %s", self.id, self.filepath, exc)
