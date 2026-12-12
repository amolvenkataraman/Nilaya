import datetime
import logging
import os
import uuid
from django.db import models, connection
from django.contrib.postgres.indexes import GinIndex
from users.models import *
from django.conf import settings
from GPSPhoto import gpsphoto
import exiftool
from PIL import Image

from photos import imaging, signed

logger = logging.getLogger(__name__)


# The camera details the API shows, by their field name, and the EXIF tag each is read from.
EXIF_FIELDS = {
    "exposure": "ExposureTime", "fnumber": "FNumber", "isospeed": "ISOSpeedRatings", "shutterspeed": "ShutterSpeedValue",
    "aperture": "ApertureValue", "flash": "Flash", "focallength": "FocalLength",
}
# Tags not kept in photo_exif_tags: columns of their own (make, model, GPS), offsets into the file, binary blobs.
EXIF_SKIP = frozenset({"Make", "Model", "GPSInfo", "ExifOffset", "InteropOffset", "MakerNote", "UserComment",
                       "PrintImageMatching", "JPEGInterchangeFormat", "JPEGInterchangeFormatLength"})
EXIF_MAX_TEXT = 256  # longer values are file data, not details


def read_gps(path, img=None):
    """(latitude, longitude, altitude or None) of a photo file, or None. GPSPhoto first (JPEGs, as before); Pillow's
    reading (photos/imaging.py) when GPSPhoto finds nothing or can't parse the file (HEIF)."""
    try:
        data = gpsphoto.getGPSData(path)
        if data.get("Latitude") is not None and data.get("Longitude") is not None:
            return data["Latitude"], data["Longitude"], data.get("Altitude")
    except Exception:
        pass
    try:
        if img is not None:
            return imaging.gps(img)
        with imaging.open_image(path) as opened:
            return imaging.gps(opened)
    except Exception:
        return None


def read_exiftool(path):
    """{"Group:Tag": value} of what exiftool reads in a file (numbers as numbers: -n), or None when it can't.
    PyExifTool hands exiftool its arguments one per line, so a line break in a file name would start new arguments of
    the name's choosing (-if runs Perl): such names are refused. Only absolute paths, so a name can't start with -."""
    if "\n" in path or "\r" in path or not os.path.isabs(path):
        logger.warning("Not reading %r with exiftool: line break in the name, or not an absolute path", path)
        return None
    try:
        with exiftool.ExifToolHelper() as et:
            return et.get_metadata(path)[0]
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


def parse_album_path(instance, filename):
    return f"photos/album/{instance.id}/{filename}"

class Album(models.Model):
    name = models.CharField(max_length=64)
    owner = models.ForeignKey(ComptechUser, on_delete=models.CASCADE, related_name='album_owner')
    parent_album = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='child_albums')
    oldestdate = models.DateTimeField(null=True, blank=True)
    newestdate = models.DateTimeField(null=True, blank=True)
    picture = models.ImageField(upload_to=parse_album_path, null=True, blank=True)
    location = models.CharField(max_length=128)
    split = models.BooleanField(default=True) # Whether photos are split in different folders by year and month
    # Faces are looked for in its photos and videos (Photos › People). Off: none are, and its faces are deleted.
    faces = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.name} [{self.owner.username}]"

class Album_Subscriber(models.Model):
    album = models.ForeignKey(Album, on_delete=models.CASCADE, related_name='users_subscribed')
    user = models.ForeignKey(ComptechUser, on_delete=models.CASCADE, related_name='album_subscribed')
    subscribe_type = models.PositiveSmallIntegerField(choices=(
        (0, 'Owner'),
        (1, 'Editor'),
        (2, 'Viewer'),
    ), default=2)
    visible = models.BooleanField(default=True)

    class Meta:
        ordering = ['album_id']

    def __str__(self):
        return f"{self.user.username} subscribed to {self.album.name}"

class Photo(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, verbose_name='ID')
    owner = models.ForeignKey(ComptechUser, on_delete=models.CASCADE, related_name='photo_owner')
    album = models.ForeignKey(Album, on_delete=models.PROTECT, related_name='photo_album')
    filepath = models.CharField(max_length=128)
    raw_filepath = models.CharField(max_length=128, null=True, blank=True)
    orig_filepath = models.CharField(max_length=128, null=True, blank=True)
    thumbnail_hash = models.CharField(max_length=32, null=True, blank=True)
    photo_hash = models.CharField(max_length=32, null=True, blank=True)

    width = models.IntegerField(null=True, blank=True)
    height = models.IntegerField(null=True, blank=True)
    thumbnail_width = models.IntegerField(null=True, blank=True)
    thumbnail_height = models.IntegerField(null=True, blank=True)
    # Bumped each time an existing thumbnail is made again (e.g. fix_orientation), so its URL changes and the
    # thumbnail can be cached forever (photos/signed.py adds it as ?v=). 0: made once.
    thumb_version = models.PositiveIntegerField(default=0)
    main_color = models.CharField(null=True, blank=True, max_length=7)

    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    altitude = models.FloatField(null=True, blank=True)
    # Named by placewise from latitude/longitude (geo.naming): the city people would say, its state or
    # province, and the country. Filled on ingest and location edits; Settings › Maintenance renames them all.
    location_city = models.CharField(max_length=128, null=True, blank=True)
    location_admin1 = models.CharField(max_length=128, null=True, blank=True)
    location_country = models.CharField(max_length=32, null=True, blank=True)
    
    orientation = models.CharField(max_length=32)
    date_taken = models.DateTimeField(auto_now=False, null=True, blank=True)

    video = models.BooleanField(default=False)
    length = models.IntegerField(null=True, blank=True)
    framerate = models.IntegerField(null=True, blank=True)
    mimetype = models.CharField(max_length=32, null=True, blank=True)
    megapixels = models.FloatField(null=True, blank=True)
    bitrate = models.IntegerField(null=True, blank=True)
    size = models.IntegerField(null=True, blank=True)
    size_total = models.IntegerField(null=True, blank=True)

    camera_make = models.CharField(max_length=32, null=True, blank=True)
    camera_model = models.CharField(max_length=32, null=True, blank=True)
    # Every plain EXIF tag the photo carries, by tag name ({"ExposureTime": "0.05", "FNumber": "1.8", ...}), as
    # text. The camera details the API shows (exposure, f-number, ISO...) are read from it (EXIF_FIELDS).
    photo_exif_tags = models.JSONField(default=dict, blank=True)

    # last_ai_processed = models.DateTimeField(auto_now=False, null=True, blank=True)
    metadata = models.JSONField(default=dict, null=True, blank=True)
    ai_index_info = models.JSONField(default=dict, null=True, blank=True)
    file_not_available = models.BooleanField(default=False)
    hidden = models.BooleanField(default=False, db_index=True, help_text="Hidden from everyone; the owner sees it only in show-hidden mode")

    # Duplicate detection — stored as flat columns for fast DB-level lookups
    md5_hash = models.CharField(max_length=32, null=True, blank=True, help_text="MD5 of the file bytes — exact duplicate detection")
    # blur_score is stored in ai_index_info["blur_score"] (AI-derived, no column needed)


    class Meta:
        indexes = [
            # Specifically indexes the 'objects' key inside the JSON
            GinIndex(fields=['ai_index_info'], name='idx_objects_gin'),
            # Timeline/album pages: newest first, keyset on (date_taken, id); also date-range counts
            models.Index(fields=['date_taken', 'id'], name='photo_date_taken_idx'),
            # Photos near a place: bounding-box query (latitude range, longitude checked in the index)
            models.Index(fields=['latitude', 'longitude'], name='photo_lat_lng_idx'),
        ]

    def __str__(self):
        return f"{self.id}, taken on {str(self.date_taken)}"

    # Text read from the files (and placewise's names for their GPS): cut to fit their columns. Postgres refuses a
    # longer value (a camera with a 40-character model name would fail its photo's ingest); SQLite would store it.
    FILE_TEXT = ("camera_make", "camera_model", "mimetype", "orientation", "location_city", "location_admin1",
                 "location_country")

    def save(self, *args, **kwargs):
        for name in self.FILE_TEXT:
            value, limit = getattr(self, name), self._meta.get_field(name).max_length
            if value is not None and len(str(value)) > limit:
                setattr(self, name, str(value)[:limit])
        super().save(*args, **kwargs)

    def save_fields(self, fields):
        """Save only `fields`: background jobs (thumbnails, metadata) work from copies that may be minutes or hours
        old, and a full save would undo what was edited meanwhile (a location, hiding). A new photo saves whole."""
        self.save(update_fields=None if self._state.adding else fields)

    def merge_ai_index_info(self, **values):
        """Set these ai_index_info keys, keeping the others: object detection and blur scoring each write their own
        key from copies that may be hours old, and writing back the whole copy would drop the other's. The row is
        re-read under a lock (Postgres; SQLite writes one at a time), so two runs at once keep both keys too."""
        from django.db import transaction
        with transaction.atomic():
            current = Photo.objects.select_for_update().filter(pk=self.pk) \
                .values_list("ai_index_info", flat=True).first()
            self.ai_index_info = {**(current or {}), **values}
            self.save(update_fields=["ai_index_info"])

    @property
    def has_raw(self):
        if self.raw_filepath and self.album and self.album.location:
            try:
                return os.path.exists(os.path.join(self.album.location, self.raw_filepath))
            except Exception:
                pass
        return False

    @property
    def has_orig(self):
        if self.orig_filepath and self.album and self.album.location:
            try:
                return os.path.exists(os.path.join(self.album.location, self.orig_filepath))
            except Exception:
                pass
        return False

    def get_path(self):
        return str(self.album.location.replace(settings.PHOTOS_ROOT, "") + self.filepath)

    def get_filepath(self):
        return str(self.album.location + self.filepath)

    def exif(self, field):
        """A camera detail by its API name ("fnumber"), from photo_exif_tags; None when the photo has none."""
        return (self.photo_exif_tags or {}).get(EXIF_FIELDS[field])

    def calculate_megapixels(self):
        if not self.video and self.width and self.height:
            self.megapixels = round((self.width * self.height) / 1000000.0, 2)
        return self.megapixels

    def refresh_city_data(self, print_=False):
        """Name the photo's place (city, state, country) from its coordinates with placewise. Left as it was
        when placewise isn't running; Settings › Maintenance can name the photos it missed later."""
        from geo import naming, service
        if not self.latitude or not self.longitude:
            return
        try:
            names = naming.name_point(self.latitude, self.longitude)
        except service.Unavailable:
            return
        for field, value in names.items():
            setattr(self, field, value)
        if print_:
            print(self.location_city, self.location_admin1, self.location_country)
        self.save(update_fields=None if self._state.adding else list(names))

    def set_location(self, lat, lng):
        """Entered coordinates (None clears them), with the city/country that go with them. A 0
        coordinate is broken GPS (BROKEN_GPS), not a place: the city/country are cleared too."""
        self.latitude, self.longitude = lat, lng
        if not lat or not lng:
            self.location_city = self.location_admin1 = self.location_country = None
            self.save(update_fields=["latitude", "longitude", "location_city", "location_admin1", "location_country"])
        else:
            self.save(update_fields=["latitude", "longitude"])
            self.refresh_city_data()  # placewise: city, state, country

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
        metadata = read_exiftool(self.album.location + (self.orig_filepath if orig else self.filepath))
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

    def update_info_video(self, orig=False, update_location=True):
        """Extract metadata for video files using ExifTool."""
        self.update_info_exiftool(orig=orig, update_location=update_location)

    def update_file_sizes(self):
        """Calculate and store size (main file KB) and size_total (main + orig + raw KB)."""
        f = self.get_filepath()
        try:
            sz = os.path.getsize(f)
            self.size = int(sz / 1024)
            if self.orig_filepath:
                try:
                    orig_p = os.path.join(self.album.location, self.orig_filepath)
                    if os.path.exists(orig_p):
                        sz += os.path.getsize(orig_p)
                except Exception: pass
            if self.raw_filepath:
                try:
                    raw_p = os.path.join(self.album.location, self.raw_filepath)
                    if os.path.exists(raw_p):
                        sz += os.path.getsize(raw_p)
                except Exception: pass
            self.size_total = int(sz / 1024)
        except (FileNotFoundError, OSError): pass

    def update_info_photo(self):
        """Extract dimensions, megapixels, GPS data, and EXIF tags for photo files using PIL and GPSPhoto."""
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
                        exif1 = {TAGS.get(key, key): value for key, value in exif.items()}
                        exif = exif1

                        def _clean_str(val):
                            if isinstance(val, str):
                                return val.replace('\x00', '').replace('\00', '').replace('\0', '')
                            return str(val) if val is not None else None

                        if 'Make' in exif:
                            self.camera_make = _clean_str(exif['Make'])
                        if 'Model' in exif:
                            self.camera_model = _clean_str(exif['Model'])
                        self.photo_exif_tags = exif_tags(exif, _clean_str)
                        if 'Orientation' in exif:
                            self.orientation = _clean_str(exif['Orientation'])
                except (AttributeError, TypeError, KeyError): pass
        except (UnidentifiedImageError, OSError): pass

    # What update_all_metadata may change: saved by name, so an edit made meanwhile (location, hidden) stays.
    METADATA_FIELDS = ["size", "size_total", "width", "height", "megapixels", "latitude", "longitude", "altitude",
                       "orientation", "camera_make", "camera_model", "photo_exif_tags", "mimetype", "bitrate", "md5_hash"]

    def update_all_metadata(self, orig=False, update_location=True):
        """Extract and save file size, EXIF/video metadata, GPS, city location info, and MD5 hash."""
        self.update_file_sizes()
        if self.video:
            self.update_info_video(orig=orig, update_location=update_location)
        else:
            self.update_info_photo()

        if self.latitude and self.longitude and self.latitude != 0 and self.longitude != 0:
            self.refresh_city_data()

        try:
            from photos.AI.duplicates import md5_hash
            self.md5_hash = md5_hash(self.get_filepath())
        except Exception: pass

        self.save_fields(self.METADATA_FIELDS)

    def get_thumb_filepath(self):
        return settings.THUMBNAIL_DIR + f"{self.id}.webp"

    def regen_hashes(self):
        """The file's and the thumbnail's URL signatures (photos/signed.py), kept for fast lookups. The thumbnail's
        is its unversioned URL's (no ?v=)."""
        self.photo_hash = signed.stored_signature(self.get_path())
        self.thumbnail_hash = signed.stored_signature(signed.thumb_path(self))
        self.save_fields(["photo_hash", "thumbnail_hash"])

    def gen_thumbnail(self, only_get_dims=False):
        from PIL import Image, ImageOps, UnidentifiedImageError

        thumb_path = self.get_thumb_filepath()
        fields = ["thumb_version", "thumbnail_width", "thumbnail_height", "main_color"]
        try:
            if not only_get_dims:
                if os.path.exists(thumb_path):
                    self.thumb_version = (self.thumb_version or 0) + 1  # a new URL for the new thumbnail
                if self.video == False:
                    with imaging.open_image(self.get_filepath()) as original:
                        # JPEGs decode straight at 1/2-1/8 of their size: a 200 MP shot is 600 MB in full.
                        original.draft(None, (1000, 1000))
                        img = ImageOps.exif_transpose(original)
                        img.thumbnail((500, 200), Image.Resampling.LANCZOS)
                        img.save(thumb_path, "WEBP", quality=85)

                else:
                    self.width, self.height, self.length, self.framerate = generate_video_thumbnail(self.get_filepath(), thumb_path)
                    fields += ["width", "height", "length", "framerate"]

            # Open the saved thumbnail and get dimensions
            with Image.open(thumb_path, formats=["WEBP"]) as thumb:
                self.thumbnail_width = thumb.size[0]
                self.thumbnail_height = thumb.size[1]

                # Get dominant color
                dominant_color = thumb.resize((1, 1)).getpixel((0, 0))  # average colour
            self.main_color = '#{:02x}{:02x}{:02x}'.format(*dominant_color)

            self.save_fields(fields)
            self.regen_hashes()

        except (FileNotFoundError, UnidentifiedImageError, OSError):
            print("Error generating thumbnail for: " + str(self.id))
            pass


class ShareAlbum(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, verbose_name='ID')
    owner = models.ForeignKey(ComptechUser, on_delete=models.CASCADE, related_name='sharealbum_owner')
    name = models.CharField(max_length=64)
    description = models.TextField(null=True, blank=True)
    public = models.BooleanField(default=False)
    cover_photo = models.ForeignKey(Photo, on_delete=models.SET_NULL, null=True, blank=True, related_name='cover_for_albums')

    def __str__(self):
        return f"ShareAlbum {self.name} [{self.owner.username}]"

class ShareAlbum_Photo(models.Model):
    sharealbum = models.ForeignKey(ShareAlbum, on_delete=models.CASCADE, related_name='sharealbum_photos')
    photo = models.ForeignKey(Photo, on_delete=models.CASCADE, related_name='photo_in_sharealbum')

    def __str__(self):
        return f"Photo {self.photo.id} in ShareAlbum {self.sharealbum.name}"

class ShareAlbum_Subscriber(models.Model):
    album = models.ForeignKey(ShareAlbum, on_delete=models.CASCADE, related_name='sharealbum_users_subscribed')
    user = models.ForeignKey(ComptechUser, on_delete=models.CASCADE, related_name='sharealbum_subscribed')
    subscribe_type = models.PositiveSmallIntegerField(choices=(
        (0, 'Owner'),
        (1, 'Editor'),
        (2, 'Viewer'),
    ), default=2)
    visible = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.user.username} subscribed to {self.album.name}"


def generate_video_thumbnail(video_path, thumb_path):
    import cv2
    from PIL import Image

    # Open video file
    cap = cv2.VideoCapture(video_path)

    if not cap.isOpened(): raise FileNotFoundError
    # Newer OpenCV builds rotate frames automatically; turn that off so the explicit
    # rotation below is applied exactly once on every version (else: sideways thumbnails).
    cap.set(cv2.CAP_PROP_ORIENTATION_AUTO, 0)

    # Read the first frame
    ret, frame = cap.read()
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

    # Resize for thumbnail
    img.thumbnail((500, 200), Image.Resampling.LANCZOS)

    # Save thumbnail
    img.save(thumb_path, "WEBP", quality=85)

    return width, height, duration, fps

def delete_photos(photos):
    """Delete photos with their files (main, original, RAW) and thumbnails. Copies of those files still in the
    library's Ingest folder go too, or the next ingest would bring them back; but only copies with the same bytes,
    compared before the library file goes: another photo that happens to have the same name stays."""
    from photos.indeximg import ingest_by_size, copies_in
    ingest = {}  # album location: its Ingest folder's files by size, walked once however many photos go
    for p in photos:
        location = p.album.location
        if location not in ingest:
            ingest[location] = ingest_by_size(location)
        files = [location + f for f in (p.filepath, p.orig_filepath, p.raw_filepath) if f]
        copies = [c for f in files if os.path.isfile(f) for c in copies_in(f, ingest[location])]

        try:
            os.remove(p.get_thumb_filepath())
        except FileNotFoundError: pass

        try:
            os.remove(p.get_filepath())
        except FileNotFoundError: pass

        try:
            if p.orig_filepath != None:
                if os.path.exists(p.album.location + p.orig_filepath):
                    os.remove(p.album.location + p.orig_filepath)
                Photo.objects.filter(album=p.album, filepath=p.orig_filepath).delete()
            if p.raw_filepath != None:
                if os.path.exists(p.album.location + p.raw_filepath):
                    os.remove(p.album.location + p.raw_filepath)
                Photo.objects.filter(album=p.album, filepath=p.raw_filepath).delete()
        except FileNotFoundError: pass

        for copy in copies:
            try:
                os.remove(copy)
            except OSError:
                pass

        p.delete()


def delete_photo(p):
    delete_photos([p])


class Face(models.Model):
    """A face found in a photo (photos/AI/faces.py): where it is and what the recognizer made of it, never who it
    is. One row per face, shared by every account that can see the photo; names are per account (FaceAssignment).
    Only kept while the photo's library has face scanning on (Album.faces; photos/people.py)."""
    photo = models.ForeignKey(Photo, on_delete=models.CASCADE, related_name="faces")
    frame = models.PositiveIntegerField(null=True, blank=True)  # a video's: the frame it was found in; a photo's: null
    # The box in the upright photo (or frame), in 1/10000ths of its width and height: the thumbnail's too, so a
    # photo's face picture is cut from the thumbnail on the fly (nothing else is stored).
    x = models.PositiveSmallIntegerField()
    y = models.PositiveSmallIntegerField()
    w = models.PositiveSmallIntegerField()
    h = models.PositiveSmallIntegerField()
    score = models.PositiveSmallIntegerField()    # the detector's confidence, in thousandths
    model = models.PositiveSmallIntegerField()    # photos/AI/faces.json "id": which detector + recognizer
    embedding = models.BinaryField()              # the direction of the recognizer's 512 numbers, int8 (faces.py)
    quality = models.PositiveSmallIntegerField()  # sharpness of the aligned face (Laplacian variance, capped)


class Person(models.Model):
    """Someone in one account's photos: a group of faces (FaceAssignment), named by the account or by linking one
    of its own contacts. Never shared with other accounts, nor through shared albums or links."""
    owner = models.ForeignKey(ComptechUser, on_delete=models.CASCADE, related_name="+")
    contact = models.ForeignKey("contacts.Person", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    name = models.CharField(max_length=128, blank=True)  # the contact's name wins while one is linked
    cover = models.ForeignKey(Face, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    hidden = models.BooleanField(default=False)  # left off the People page (strangers), still gets their faces
    centroid = models.BinaryField()  # the direction of the mean of its faces' embeddings, int8
    # Others of the account's people this one isn't ("No" to "Same person?"), kept on both: never suggested again.
    not_same = models.JSONField(default=list, blank=True)

    @property
    def label(self):
        return (self.contact.name if self.contact_id else self.name) or ""


class FaceAssignment(models.Model):
    """Who a face is, for one account: put there by clustering (auto), confirmed by the account, or rejected
    ("not this person": the face is never given to anyone again by clustering); or hidden (no person: nobody,
    left out of People and the info panel, never grouped) until the account shows it again."""
    AUTO, CONFIRMED, REJECTED, HIDDEN = 0, 1, 2, 3
    account = models.ForeignKey(ComptechUser, on_delete=models.CASCADE, related_name="+")
    face = models.ForeignKey(Face, on_delete=models.CASCADE, related_name="assignments")
    person = models.ForeignKey(Person, on_delete=models.CASCADE, null=True, related_name="assignments")
    source = models.PositiveSmallIntegerField(choices=((AUTO, "auto"), (CONFIRMED, "confirmed"), (REJECTED, "rejected"),
                                                       (HIDDEN, "hidden")))

    class Meta:
        constraints = [models.UniqueConstraint(fields=["account", "face"], name="face_assignment_once")]


class PhotoLocationCache(models.Model):
    album_id = models.IntegerField()
    lat = models.FloatField()
    lng = models.FloatField()
    on_plane = models.BooleanField()
    dt_year = models.IntegerField()
    cnt = models.IntegerField()

    class Meta:
        managed = False  # 🔴 VERY IMPORTANT
        db_table = 'photos_photo_location_cache'
        unique_together = ['album_id', 'lat', 'lng', 'on_plane', 'dt_year', 'cnt']

class PhotoDaily(models.Model):
    """Per library album and local day: counts, sizes, video length (hidden photos left out).
    A materialized view on Postgres (migration 0026), a plain view on SQLite. Days are in settings.TIME_ZONE and
    begin at DAY_OFFSET past midnight (migration 0036), the default day start in users.preferences."""
    DAY_OFFSET = datetime.timedelta(hours=5)
    id = models.CharField(max_length=40, primary_key=True)
    album_id = models.IntegerField()
    day = models.DateField()
    photos = models.IntegerField()
    videos = models.IntegerField()
    size_kb = models.BigIntegerField()
    size_total_kb = models.BigIntegerField()
    length_s = models.BigIntegerField()

    class Meta:
        managed = False
        db_table = 'photos_photo_daily'


# Photos taken at or above this altitude (metres) count as "on a plane": left out of heatmaps and place lists.
PLANE_ALTITUDE_M = 2000

# A coordinate of exactly 0 is broken GPS (some phones write the right latitude with longitude 0.0,
# which lands in southern France), not a photo on the equator or meridian: treated as no location.
BROKEN_GPS = models.Q(latitude=0) | models.Q(longitude=0)

MATVIEWS = ('photos_photo_location_cache', 'photos_photo_daily')


def refresh_photo_matviews(views=MATVIEWS):
    """Refresh the photo materialized views (migrations 0025, 0026) after ingest or hiding.
    CONCURRENTLY keeps them readable while refreshing. SQLite uses plain views: nothing to do.
    Each refresh re-reads the whole photo table, so pass only the views a change can affect.
    For changes made in a request, use photos.cache.schedule_matview_refresh (coalesced, in Celery)."""
    from .cache import bump
    bump()  # cached photo stats are stale too
    if connection.vendor != 'postgresql':
        return
    import contextlib
    from django.db import transaction
    with connection.cursor() as cursor:
        for view in views:
            try:
                # Inside a transaction (tests, atomic requests) a failed attempt must not abort it: savepoint.
                with transaction.atomic() if connection.in_atomic_block else contextlib.nullcontext():
                    cursor.execute(f'REFRESH MATERIALIZED VIEW CONCURRENTLY {view};')
            except Exception:  # first refresh after creation, or no unique index yet
                cursor.execute(f'REFRESH MATERIALIZED VIEW {view};')


refresh_photo_location_cache = refresh_photo_matviews  # old name, still used by ingest code
