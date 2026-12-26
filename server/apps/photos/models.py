import datetime
import os
import uuid

from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.db import connection, models
from django.utils import timezone

from apps.photos import signed
from apps.photos.photofile import EXIF_FIELDS, PhotoFile
from nilaya import registry
from nilaya.colours import validate_hex
from nilaya.sdk import services
from nilaya.sdk.models import Member, uuid_pk
from nilaya.users.models import User

# What a library holds. Screenshots live in libraries of their own and never show next to photos: each item's kind
# is copied from its library (Photo.kind), and the default managers below return photos and photo libraries only,
# so every photo page, count, map and album leaves screenshots out without having to remember to
# (photos/screenshots/, photos/test_screenshots_leak.py). Photos in Trash (Photo.trashed_at, photos/trash.py) are left
# out of both the same way.
PHOTOS, SCREENSHOTS = "photos", "screenshots"  # Library.kind
PHOTO, SCREENSHOT = "photo", "screenshot"  # Photo.kind
KIND_OF_LIBRARY = {PHOTOS: PHOTO, SCREENSHOTS: SCREENSHOT}

# Roles of library and album members. Owners and editors change what's in it (ingest, hide, delete, add photos to
# an album); viewers only see it.
ROLES = ("owner", "editor", "viewer")
EDITORS = ("owner", "editor")


class PhotosOnly(models.Manager):
    """Photo.objects: photos only (kind PHOTO), not the ones in Trash. Screenshots are reached through
    photos.screenshots.models.Screenshot; code that must see every row (ingest's name check, deleting an original's
    row, Trash itself) uses Photo.all_kinds."""

    def get_queryset(self):
        return super().get_queryset().filter(kind=PHOTO, trashed_at=None)


class MemberQuerySet(models.QuerySet):
    def editing(self):
        """The rows of members who may change the library's (or album's) photos: owners and editors."""
        return self.filter(role__in=EDITORS)


class PhotoLibrariesOnly(models.Manager.from_queryset(MemberQuerySet)):
    """LibraryMember.objects: memberships of photo libraries only, so a screenshot library is never listed
    with the photo libraries (Sources, Storage, search's library names, the hidden-photo rules)."""

    def get_queryset(self):
        return super().get_queryset().filter(library__kind=PHOTOS)


class Library(models.Model):
    """A folder of photos (or screenshots) on the server, with an Ingest folder that new files arrive in."""
    name = models.CharField(max_length=64)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='photo_libraries')
    path = models.CharField(max_length=128, unique=True)  # two libraries never share a folder (or an Ingest)
    split = models.BooleanField(default=True) # Whether photos are split in different folders by year and month
    kind = models.CharField(max_length=16, default=PHOTOS, choices=((PHOTOS, "Photos"), (SCREENSHOTS, "Screenshots")))
    # A photo library's "screenshots go to": screenshots arriving in its Ingest are filed in this screenshot library
    # instead, and its photos that may be screenshots are listed for review (photos.screenshots). None: neither.
    screenshots_to = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True,
                                       related_name='screenshots_from', limit_choices_to={"kind": SCREENSHOTS})
    # Faces are looked for in its photos and videos (Photos › People). Off: none are, and its faces are deleted.
    faces = models.BooleanField(default=True)
    # Days a file stays in Ingest once the library holds the same bytes, per kind; None: the server's default
    # ([photos] keep_*_days in nilaya.toml). ingest.keep_days reads them.
    keep_photos_days = models.PositiveSmallIntegerField(null=True, blank=True)
    keep_videos_days = models.PositiveSmallIntegerField(null=True, blank=True)
    keep_raw_days = models.PositiveSmallIntegerField(null=True, blank=True)
    # Files in its Ingest that can't be opened, as the last ingest found them: [{"name": in Ingest, "why": plain
    # words}] (photos/broken.py). They stay there.
    refused = models.JSONField(default=list, blank=True)

    class Meta:
        verbose_name_plural = "libraries"

    def __str__(self):
        return f"{self.name} [{self.owner.username}]"

    @property
    def photo_kind(self):
        return KIND_OF_LIBRARY[self.kind]


class LibraryMember(Member):
    """Someone's access to a library: its owner, editors (who ingest, hide and delete) and viewers. `visible`: shown
    in their timeline and stats (Sources)."""
    library = models.ForeignKey(Library, on_delete=models.CASCADE, related_name='members')
    role = models.CharField(max_length=12, choices=tuple((r, r.capitalize()) for r in ROLES), default='viewer')

    objects = PhotoLibrariesOnly()
    all_kinds = MemberQuerySet.as_manager()

    class Meta:
        ordering = ['library_id']
        base_manager_name = "all_kinds"
        constraints = [models.UniqueConstraint(fields=['library', 'user'], name='photos_library_member_uniq')]

    def __str__(self):
        return f"{self.user.username} subscribed to {self.library.name}"

    @property
    def can_edit(self):
        return self.role in EDITORS


class Photo(PhotoFile, models.Model):
    # Random (uuid4), not time-ordered: _random_pick (api_common) relies on ids spread evenly over the UUID space.
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, verbose_name='ID')
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='photos')  # who imported it
    library = models.ForeignKey(Library, on_delete=models.PROTECT, related_name='photos')
    # Relative to its library's path.
    filepath = models.CharField(max_length=512)
    raw_filepath = models.CharField(max_length=512, null=True, blank=True)
    orig_filepath = models.CharField(max_length=512, null=True, blank=True)
    # A Live Photo's clip, kept next to it as a RAW is (photos/live.py), and the clip's MD5 (md5_hash is the photo's).
    live_filepath = models.CharField(max_length=512, null=True, blank=True)
    live_md5 = models.CharField(max_length=32, null=True, blank=True)
    # A motion photo's clip is inside its own file: where its bytes start there, and how many they are.
    motion_start = models.PositiveIntegerField(null=True, blank=True)
    motion_size = models.PositiveIntegerField(null=True, blank=True)
    # What iPhones write in both files of a Live Photo, so they find each other whichever arrives first.
    content_id = models.CharField(max_length=64, null=True, blank=True)
    thumbnail_hash = models.CharField(max_length=32, null=True, blank=True)
    photo_hash = models.CharField(max_length=32, null=True, blank=True)

    width = models.IntegerField(null=True, blank=True)
    height = models.IntegerField(null=True, blank=True)
    thumbnail_width = models.IntegerField(null=True, blank=True)
    thumbnail_height = models.IntegerField(null=True, blank=True)
    # Bumped each time an existing thumbnail is made again (e.g. fix_orientation), so its URL changes and the
    # thumbnail can be cached forever (photos/signed.py adds it as ?v=). 0: made once.
    thumb_version = models.PositiveIntegerField(default=0)
    colour = models.CharField(max_length=7, blank=True, default='', validators=[validate_hex])  # its thumbnail's average

    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    altitude = models.FloatField(null=True, blank=True)
    # Named by placewise from latitude/longitude (place_names.py): the city people would say, its state or
    # province, and the country. Filled on ingest and location edits; Settings › Maintenance renames them all.
    location_city = models.CharField(max_length=128, null=True, blank=True)
    location_admin1 = models.CharField(max_length=128, null=True, blank=True)
    location_country = models.CharField(max_length=32, null=True, blank=True)
    
    orientation = models.PositiveSmallIntegerField(null=True, blank=True)  # EXIF orientation, 1-8 (photos only)
    date_taken = models.DateTimeField(auto_now=False, null=True, blank=True)

    video = models.BooleanField(default=False)
    duration_s = models.IntegerField(null=True, blank=True)  # a video's
    framerate = models.IntegerField(null=True, blank=True)
    mimetype = models.CharField(max_length=32, null=True, blank=True)
    megapixels = models.FloatField(null=True, blank=True)
    bitrate = models.IntegerField(null=True, blank=True)
    size_kb = models.IntegerField(null=True, blank=True)  # the file the app shows
    size_total_kb = models.IntegerField(null=True, blank=True)  # with its original, RAW and Live Photo clip

    camera_make = models.CharField(max_length=32, null=True, blank=True)
    camera_model = models.CharField(max_length=32, null=True, blank=True)
    # Every plain EXIF tag the photo carries, by tag name ({"ExposureTime": "0.05", "FNumber": "1.8", ...}), as
    # text. The camera details the API shows (exposure, f-number, ISO...) are read from it (EXIF_FIELDS).
    exif = models.JSONField(default=dict, blank=True)

    ai_index_info = models.JSONField(default=dict, null=True, blank=True)
    # Words about it, shown to everyone who sees it. Filled from the file on import and edited by the library's owner
    # and editors; the file keeps its own. Null: its file wasn't read for one yet (captions.py).
    caption = models.TextField(null=True, blank=True)
    file_not_available = models.BooleanField(default=False)
    hidden = models.BooleanField(default=False, db_index=True, help_text="Hidden from everyone; the owner sees it only in show-hidden mode")
    # When it was put in Trash; None: it isn't there. Nothing else about it changes, on disk or in other rows, so
    # restoring it brings everything back. The default managers leave it out (photos/trash.py).
    trashed_at = models.DateTimeField(null=True, blank=True)

    # Duplicate detection — stored as flat columns for fast DB-level lookups
    md5_hash = models.CharField(max_length=32, null=True, blank=True, help_text="MD5 of the file bytes — exact duplicate detection")
    # blur_score is stored in ai_index_info["blur_score"] (AI-derived, no column needed)
    # PHOTO or SCREENSHOT: always its library's kind (set from it when the row is made, and by moves between kinds).
    kind = models.CharField(max_length=10, default=PHOTO, choices=((PHOTO, "Photo"), (SCREENSHOT, "Screenshot")))
    # Screenshots only (photos/screenshots): the app it was taken in (from its name when the phone put it there, or
    # given by hand), the kind of device whose screen it is (screens.device: phone, tablet, computer; '' unknown),
    # and for a capture of several monitors {"boxes": [[x, y, w, h] in 1/10000ths, ...], "shown": the
    # one its tile shows, len(boxes) for all of it} (screens.read_monitors). Kept as they were if it becomes a photo.
    app = models.CharField(max_length=64, blank=True, default="", db_index=True)
    device = models.CharField(max_length=8, blank=True, default='', choices=(
        ('', 'Unknown'), ('phone', 'Phone'), ('tablet', 'Tablet'), ('computer', 'Computer')))
    monitors = models.JSONField(null=True, blank=True)

    objects = PhotosOnly()
    all_kinds = models.Manager()

    class Meta:
        base_manager_name = "all_kinds"  # saves, deletes and related-object access see every row
        indexes = [
            # The screenshot pages: newest first within a kind (photo pages use photo_date_taken_idx)
            models.Index(fields=['kind', 'date_taken', 'id'], name='photo_kind_date_idx'),
            # Specifically indexes the 'objects' key inside the JSON
            GinIndex(fields=['ai_index_info'], name='idx_objects_gin'),
            # Timeline/album pages: newest first, keyset on (date_taken, id); also date-range counts
            models.Index(fields=['date_taken', 'id'], name='photo_date_taken_idx'),
            # Photos near a place: bounding-box query (latitude range, longitude checked in the index)
            models.Index(fields=['latitude', 'longitude'], name='photo_lat_lng_idx'),
            # Whose original or RAW is this file (api_insights._pool): without them SQLite reads the library per photo
            models.Index(fields=['library', 'orig_filepath'], name='photo_orig_idx', condition=models.Q(orig_filepath__isnull=False)),
            models.Index(fields=['library', 'raw_filepath'], name='photo_raw_idx', condition=models.Q(raw_filepath__isnull=False)),
            # Searching captions reads only the photos that have one
            models.Index(fields=['library'], condition=models.Q(caption__gt=''), name='photo_captioned_idx'),
            # The other file of a Live Photo, looked up as each one arrives
            models.Index(fields=['content_id'], name='photo_content_id_idx', condition=models.Q(content_id__isnull=False)),
            # Trash: its list, count and daily clean-up, over only the few photos in it
            models.Index(fields=['trashed_at'], name='photo_trashed_idx', condition=models.Q(trashed_at__isnull=False)),
        ]

    def __str__(self):
        return f"{self.id}, taken on {str(self.date_taken)}"

    # Text read from the files (and placewise's names for their GPS): cut to fit their columns. Postgres refuses a
    # longer value (a camera with a 40-character model name would fail its photo's ingest); SQLite would store it.
    FILE_TEXT = ("camera_make", "camera_model", "mimetype", "location_city", "location_admin1", "location_country")

    def save(self, *args, **kwargs):
        if self._state.adding and self.library_id:
            self.kind = self.library.photo_kind  # a screenshot can't be made a photo by forgetting to say so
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
            current = Photo.all_kinds.select_for_update().filter(pk=self.pk) \
                .values_list("ai_index_info", flat=True).first()
            self.ai_index_info = {**(current or {}), **values}
            self.save(update_fields=["ai_index_info"])

    @property
    def has_raw(self):
        if self.raw_filepath and self.library and self.library.path:
            try:
                return os.path.exists(os.path.join(self.library.path, self.raw_filepath))
            except Exception:
                pass
        return False

    @property
    def has_orig(self):
        if self.orig_filepath and self.library and self.library.path:
            try:
                return os.path.exists(os.path.join(self.library.path, self.orig_filepath))
            except Exception:
                pass
        return False

    def get_path(self, filepath=None):
        """Its file (or `filepath`, one kept next to it) under PHOTOS_ROOT, as signed URLs name it."""
        return str(self.library.path.replace(settings.PHOTOS_ROOT, "") + (filepath or self.filepath))

    def get_filepath(self):
        return str(self.library.path + self.filepath)

    def camera_detail(self, field):
        """A camera detail by its API name ("fnumber"), from exif; None when the photo has none."""
        return (self.exif or {}).get(EXIF_FIELDS[field])

    def calculate_megapixels(self):
        if not self.video and self.width and self.height:
            self.megapixels = round((self.width * self.height) / 1000000.0, 2)
        return self.megapixels

    def refresh_city_data(self, print_=False):
        """Name the photo's place (city, state, country) from its coordinates with placewise. Left as it was
        when placewise isn't running; Settings › Maintenance can name the photos it missed later."""
        from nilaya.geo import service

        from .place_names import name_point
        if not self.latitude or not self.longitude:
            return
        try:
            names = name_point(self.latitude, self.longitude)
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

    def get_thumb_filepath(self):
        return settings.THUMBNAIL_DIR + f"{self.id}.webp"

    def regen_hashes(self):
        """The file's and the thumbnail's URL signatures (photos/signed.py), kept for fast lookups. The thumbnail's
        is its unversioned URL's (no ?v=)."""
        self.photo_hash = signed.stored_signature(self.get_path())
        self.thumbnail_hash = signed.stored_signature(signed.thumb_path(self))
        self.save_fields(["photo_hash", "thumbnail_hash"])

    def thumbnail_box(self, monitors=0):
        """The one thumbnail's bounding box. Screenshots get a bigger one, for the photo timeline's row heights: a
        1080x2460 phone shot is a legible 211x480 tile instead of 88x200, and a capture of several monitors gets
        signals.json "thumb_px" of width for each to be its own tile (three 16:9 ones: 1920x360)."""
        if self.kind != SCREENSHOT:
            return (500, 200)
        from apps.photos.screenshots.screens import MONITORS
        return (max(1000, MONITORS["thumb_px"] * monitors), 480)


class Favourite(models.Model):
    """Someone's heart on a photo: their own, never seen by others (favourites.py)."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='+')
    photo = models.ForeignKey(Photo, on_delete=models.CASCADE, related_name='+')

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'photo'], name='photos_favourite_uniq')]


class Album(models.Model):
    """A shared album: photos picked from libraries, shown to its members, or to anyone with the link when public."""
    id = uuid_pk()
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='photo_albums')
    name = models.CharField(max_length=64)
    description = models.TextField(null=True, blank=True)
    public = models.BooleanField(default=False)
    cover_photo = models.ForeignKey(Photo, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Album {self.name} [{self.owner.username}]"


class AlbumPhoto(models.Model):
    album = models.ForeignKey(Album, on_delete=models.CASCADE, related_name='entries')
    photo = models.ForeignKey(Photo, on_delete=models.CASCADE, related_name='album_entries')
    added_at = models.DateTimeField(default=timezone.now)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['album', 'photo'], name='photos_album_photo_uniq')]

    def __str__(self):
        return f"Photo {self.photo_id} in album {self.album.name}"


class AlbumMember(Member):
    """Someone an album is shared with: editors add and remove photos, viewers look. Its owner has a row too."""
    album = models.ForeignKey(Album, on_delete=models.CASCADE, related_name='members')
    role = models.CharField(max_length=12, choices=tuple((r, r.capitalize()) for r in ROLES), default='viewer')

    objects = MemberQuerySet.as_manager()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['album', 'user'], name='photos_album_member_uniq')]

    def __str__(self):
        return f"{self.user.username} subscribed to {self.album.name}"


class Face(models.Model):
    """A face found in a photo (photos/AI/faces.py): where it is and what the recognizer made of it, never who it
    is. One row per face, shared by every account that can see the photo; names are per account (FaceAssignment).
    Only kept while the photo's library has face scanning on (Library.faces; photos/people.py)."""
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


class FacePerson(models.Model):
    """Someone in one account's photos: a group of faces (FaceAssignment), named by the account or by linking one
    of its own contacts. Never shared with other accounts, nor through shared albums or links."""
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    # One of the owner's Contacts contacts (no foreign key: photos/receivers.py clears or moves it).
    contact_ref = models.UUIDField(null=True, blank=True, db_index=True)
    name = models.CharField(max_length=128, blank=True)  # the linked contact's name wins (FacePerson.label)
    cover = models.ForeignKey(Face, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    cover_chosen = models.BooleanField(default=False)  # picked by the account: kept; else the best face (people.refresh)
    hidden = models.BooleanField(default=False)  # left off the People page (strangers), still gets their faces
    centroid = models.BinaryField()  # the direction of the mean of its faces' embeddings, int8
    # Others of the account's people this one isn't ("No" to "Same person?"), kept on both: never suggested again.
    not_same = models.JSONField(default=list, blank=True)

    @property
    def linked(self):
        """The linked contact's id, while the photos.contacts integration is on; else None (the link is kept)."""
        return self.contact_ref if self.contact_ref and registry.on("photos.contacts") else None

    @property
    def contact(self):
        """The linked contact (its name fields, from Contacts), while the photos.contacts integration is on; else
        None. Lists look theirs up at once first (with_contacts); one person alone looks its own up."""
        if not self.linked:
            return None
        if getattr(self, "_contact_of", None) != self.contact_ref:  # not looked up yet, or linked to another since
            with_contacts([self])
        return self._contact

    @property
    def label(self):
        """The linked contact's name, else its own; "" when unnamed."""
        return (self.contact.name if self.contact else self.name) or ""


def with_contacts(persons):
    """Look up the linked contacts of these people (FacePerson.contact) in one query per owner. Returns them."""
    contacts = services.get("contacts")  # there while photos.contacts is on (FacePerson.linked)
    owners = {}
    for person in persons:
        if person.linked:
            owners.setdefault(person.owner_id, set()).add(person.contact_ref)
    found = {}
    for owner_id, refs in owners.items():
        found.update(contacts.named(owner_id, refs) if contacts else {})
    for person in persons:
        if person.linked:
            person._contact, person._contact_of = found.get(person.contact_ref), person.contact_ref
    return persons


class FaceAssignment(models.Model):
    """Who a face is, for one account (`user`): put there by clustering (auto), confirmed by the account, or rejected
    ("not this person": the face is never given to anyone again by clustering); or hidden (no person: nobody,
    left out of People and the info panel, never grouped) until the account shows it again."""
    AUTO, CONFIRMED, REJECTED, HIDDEN = "auto", "confirmed", "rejected", "hidden"
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    face = models.ForeignKey(Face, on_delete=models.CASCADE, related_name="assignments")
    person = models.ForeignKey(FacePerson, on_delete=models.CASCADE, null=True, related_name="assignments")
    source = models.CharField(max_length=9, choices=((AUTO, "Auto"), (CONFIRMED, "Confirmed"), (REJECTED, "Rejected"),
                                                     (HIDDEN, "Hidden")))

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "face"], name="face_assignment_once")]


class PhotoLocationCache(models.Model):
    library_id = models.IntegerField()
    lat = models.FloatField()
    lng = models.FloatField()
    on_plane = models.BooleanField()
    dt_year = models.IntegerField()
    cnt = models.IntegerField()

    class Meta:
        managed = False  # 🔴 VERY IMPORTANT
        db_table = 'photos_photo_location_cache'
        unique_together = ['library_id', 'lat', 'lng', 'on_plane', 'dt_year', 'cnt']

class PhotoDaily(models.Model):
    """Per library and local day: counts, sizes, video length (hidden photos left out).
    A materialized view on Postgres, a plain view on SQLite (sql/daily.*.sql). Days are in settings.TIME_ZONE and
    begin at DAY_OFFSET past midnight, the default day start in users.preferences."""
    DAY_OFFSET = datetime.timedelta(hours=5)
    id = models.CharField(max_length=40, primary_key=True)
    library_id = models.IntegerField()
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
    """Refresh the photo materialized views (sql/) after ingest or hiding.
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



from apps.photos.screenshots.models import Screenshot, ScreenshotCandidate  # noqa: E402,F401  (registers them)
