import datetime as _dt
import json
import uuid
from pathlib import Path

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import IntegrityError, models, transaction
from django.db.models import Q
from django.utils import timezone

from nilaya.colours import validate_hex
from nilaya.sdk.models import Member as SdkMember
from nilaya.sdk.models import uuid_pk
from nilaya.users.models import User
from nilaya.users.preferences import zone_named

from . import recurrence as rec

# Icon keys for calendars, events and categories (a superset of the Habits icon set;
# the UI draws them). Served by GET /api/v3/calendar/icons.
ICONS = (
    "calendar", "clock", "bell", "flag", "star", "heart", "smile", "users", "user", "home", "briefcase",
    "school", "book", "pen", "brain", "target", "laptop", "code", "phone", "video", "alert", "dots",
    "coffee", "utensils", "cart", "dollar", "gift", "cake", "party", "trophy", "music", "camera", "palette",
    "run", "bike", "dumbbell", "pill", "stethoscope", "bed", "moon", "sun", "leaf", "tree", "drop", "paw",
    "baby", "plane", "car", "train", "map-pin", "globe", "wrench", "sparkles", "ban",
)
# The categories a new person starts with: (key, name, icon); colour "" = use the calendar colour. The key stays when
# the category is renamed, so code can find "the meeting category" whatever it's called. The first is the default
# ("Uncategorized": can't be deleted, events without a category get it). "tech_break" exists only in data from v2.
STARTER_CATEGORIES = (
    ("uncategorized", "Uncategorized", ""), ("meeting", "Meeting", "users"), ("focus", "Focus Time", "target"),
    ("break", "Break Time", "coffee"), ("study", "Study", "book"), ("work", "Work", "briefcase"),
    ("personal", "Personal", "smile"), ("exam", "Test / Exam", "alert"), ("lecture", "Lecture", "school"),
    ("other", "Other", "dots"),
)
DEFAULT_CATEGORY = "uncategorized"
# Whose events someone sharing only event types as busy shares (Member.busy_detail "type").
TYPE_BUSY_CATEGORIES = ("meeting", "focus", "study", "work", "personal", "tech_break", "lecture")
MEETING_CATEGORY, FOCUS_CATEGORY = "meeting", "focus"  # Insights' meeting and focus hours
ROLES = ("owner", "admin", "viewer")
EDITORS = ("owner", "admin")
# Calendar kinds, the fields of a synced event people may change, and the registry of generated calendars'
# providers (docs/calendar/KINDS.md).
KINDS_CONFIG = json.loads(Path(__file__).with_name("calendar_kinds.json").read_text())
SYNCED_EDITABLE = frozenset(KINDS_CONFIG["synced_editable"])


class Invite(models.Model):
    ROLES = (("admin", "Admin"), ("viewer", "Viewer"))
    calendar = models.ForeignKey('Calendar', on_delete=models.CASCADE)
    code = models.CharField(max_length=8, unique=True)
    uses = models.IntegerField(default=0)
    active = models.BooleanField(default=True)
    expires_at = models.DateTimeField(null=True, blank=True)       # null = never
    max_uses = models.PositiveIntegerField(null=True, blank=True)   # null = unlimited
    role = models.CharField(max_length=12, choices=ROLES, default="viewer")  # granted on join

    def __str__(self):
        return f"{self.code}, for {self.calendar.name}"

    def problem(self, now=None):
        """Why this invite can't be used right now, or None."""
        if not self.active:
            return "Invite code is not active"
        if self.expires_at and self.expires_at <= (now or timezone.now()):
            return "Invite code has expired"
        if self.max_uses is not None and self.uses >= self.max_uses:
            return "Invite code has been used up"
        return None

    def claim(self):
        """Count one use, atomically and within max_uses. False if it was used up meanwhile."""
        qs = Invite.objects.filter(pk=self.pk).filter(Q(max_uses__isnull=True) | Q(uses__lt=models.F("max_uses")))
        if qs.update(uses=models.F("uses") + 1) != 1:
            return False
        self.uses += 1
        return True

def user_brief(user):
    """The minimum other people need to recognise a user."""
    return {"id": str(user.id), "username": user.username,
            "first_name": user.first_name, "last_name": user.last_name}

class Calendar(models.Model):
    SOURCES = (('', 'None'), ('ics', 'iCalendar'), ('google', 'Google Calendar'), ('wcms', 'UWaterloo WCMS'))

    id = uuid_pk()
    legacy_id = models.PositiveIntegerField(null=True, blank=True, unique=True)  # v2's id: old public links use it
    name = models.CharField(max_length=64)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='calendar_owner')
    colour = models.CharField(max_length=7, blank=True, default='', validators=[validate_hex])
    icon = models.CharField(max_length=24, blank=True, default='')
    description = models.TextField(blank=True, default='')
    public = models.BooleanField(default=False)
    active = models.BooleanField(default=True)
    source = models.CharField(max_length=8, choices=SOURCES, blank=True, default='')  # where its events sync from
    calendar_url = models.CharField(max_length=256, blank=True, default='')
    # own: yours, and it may also import events from its source (those keep the source's times and text);
    # subscribed: a read-only copy of one online source (any source); generated: events a provider computes on request,
    # none stored (generator = {"provider": key, "spec": {...}}).
    kind = models.CharField(max_length=10, choices=(('own', 'Own'), ('subscribed', 'Subscribed'),
                                                    ('generated', 'Generated')), default='own')
    generator = models.JSONField(null=True, blank=True)
    time_zone = models.CharField(max_length=64, blank=True, default='')  # "" = settings.TIME_ZONE
    tags = models.JSONField(default=list, blank=True)
    auto_sync = models.BooleanField(default=False)
    # Sync window: [first of this month − past, first of this month + future months)
    sync_past_months = models.PositiveSmallIntegerField(default=1)
    sync_future_months = models.PositiveSmallIntegerField(default=12)
    last_synced_at = models.DateTimeField(null=True, blank=True)
    last_sync_error = models.TextField(blank=True, default='')
    sync_etag = models.CharField(max_length=256, blank=True, default='')
    sync_last_modified = models.CharField(max_length=64, blank=True, default='')
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    def  __str__(self):
        return f"{self.name}, Owner: {self.owner.username}"

    @property
    def tz(self):
        return zone_named(self.time_zone)

    def role_of(self, user, member=None):
        """'owner', 'admin', 'viewer' (from the user's member row; the owner always has the owner role), or None."""
        if user is None or not user.is_authenticated:
            return None
        if self.owner_id == user.id:
            return "owner"
        if member is None:
            member = self.members.filter(user=user).first()
        return member.role if member is not None else None

    def can_edit(self, user):
        return self.role_of(user) in EDITORS

    @classmethod
    def by_link(cls, ident):
        """The calendar a link names: its UUID, or v2's integer id (legacy_id) in links made before 3.0. None if
        neither."""
        ident = str(ident)
        if ident.isdigit():
            return cls.objects.filter(legacy_id=int(ident)).first()
        try:
            return cls.objects.filter(id=uuid.UUID(ident)).first()
        except ValueError:
            return None

class Member(SdkMember):
    """Someone's access to a calendar: the owner (who keeps a row: it holds their colour, visibility and reminder
    switch), admins, who edit, and viewers."""
    ROLES = tuple((r, r.capitalize()) for r in ROLES)
    # What the member shares as their availability (/calendar/availability): nothing, the busy times of the
    # starter categories that are work ("type"), or every busy time.
    BUSY = (('none', 'None'), ('type', 'Event type only'), ('all', 'All'))
    calendar = models.ForeignKey(Calendar, on_delete=models.CASCADE, related_name='members')
    role = models.CharField(max_length=12, choices=ROLES, default='viewer')
    busy_detail = models.CharField(max_length=4, choices=BUSY, default='none')
    colour = models.CharField(max_length=7, blank=True, default='', validators=[validate_hex])  # '' = the calendar's
    notify = models.BooleanField(default=True)  # False = no automatic reminders from this calendar

    class Meta:
        constraints = [models.UniqueConstraint(fields=['calendar', 'user'], name='calendar_member_uniq')]

    def __str__(self):
        return f"{self.user.username} subscribed to {self.calendar.name}"

class Category(models.Model):
    """A user's own event categories. Events use their calendar owner's categories. Each owner has one default
    (their "Uncategorized", key DEFAULT_CATEGORY): it can't be deleted and isn't exported as a category."""
    id = uuid_pk()
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='event_categories')
    name = models.CharField(max_length=64)
    # "" = use the calendar colour
    colour = models.CharField(max_length=7, blank=True, default='', validators=[validate_hex])
    icon = models.CharField(max_length=24, blank=True, default='')
    position = models.IntegerField(default=0)
    key = models.CharField(max_length=16, blank=True, default='')  # a starter category's (STARTER_CATEGORIES); '' = made by the user
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = 'categories'
        ordering = ['position', 'name']
        constraints = [models.UniqueConstraint(fields=['owner', 'key'], condition=~Q(key=''),
                                               name='calendar_category_one_per_key')]

    def __str__(self):
        return f"{self.name} ({self.owner_id})"

    @property
    def default(self):
        return self.key == DEFAULT_CATEGORY

    @classmethod
    def ensure_defaults(cls, owner_id):
        """Give a user the starter categories the first time they need any."""
        if cls.objects.filter(owner_id=owner_id).exists():
            return
        try:
            with transaction.atomic():
                cls.objects.bulk_create([cls(owner_id=owner_id, key=key, name=name, icon=icon, position=pos)
                                         for pos, (key, name, icon) in enumerate(STARTER_CATEGORIES)])
        except IntegrityError:  # made concurrently
            pass

    @classmethod
    def default_for(cls, owner_id, cache=None):
        """The owner's default category (made, with the starter set, on first use)."""
        if cache is not None and owner_id in cache:
            return cache[owner_id]
        cat = cls.objects.filter(owner_id=owner_id, key=DEFAULT_CATEGORY).first()
        if cat is None:
            cls.ensure_defaults(owner_id)
            cat = cls.objects.filter(owner_id=owner_id, key=DEFAULT_CATEGORY).first()
        if cat is None:  # they had categories but lost the default somehow
            key, name, icon = STARTER_CATEGORIES[0]
            try:
                with transaction.atomic():
                    cat = cls.objects.create(owner_id=owner_id, key=key, name=name, icon=icon, position=-1)
            except IntegrityError:
                cat = cls.objects.get(owner_id=owner_id, key=DEFAULT_CATEGORY)
        if cache is not None:
            cache[owner_id] = cat
        return cat

    def brief(self):
        return {"id": str(self.id), "name": self.name, "colour": self.colour, "icon": self.icon}


class EventManager(models.Manager):
    def bulk_create(self, objs, *args, **kwargs):
        objs = list(objs)
        cache = {}
        for o in objs:
            o.normalize(category_cache=cache)
        return super().bulk_create(objs, *args, **kwargs)


_SNAPSHOT = ("kind", "start_at", "end_at", "start_on", "end_on", "calendar_id")


class Event(models.Model):
    KINDS = (('event', 'Event'), ('all_day', 'All day'), ('deadline', 'Deadline'))
    STATUSES = (('confirmed', 'Confirmed'), ('tentative', 'Tentative'), ('cancelled', 'Cancelled'))
    TRANSPARENCIES = (('busy', 'Busy'), ('free', 'Free'))
    VISIBILITIES = (('default', 'Default'), ('public', 'Public'), ('private', 'Private'))

    id = uuid_pk()
    calendar = models.ForeignKey(Calendar, on_delete=models.CASCADE)
    name = models.CharField(max_length=256, null=False, blank=False)
    kind = models.CharField(max_length=8, choices=KINDS, default='event')
    # Timed events: UTC instants. All-day events: start_on/end_on (end exclusive) are the
    # truth and start_at/end_at are derived at local midnight. Deadlines: no end.
    start_at = models.DateTimeField()
    end_at = models.DateTimeField(null=True, blank=True)
    start_on = models.DateField(null=True, blank=True)
    end_on = models.DateField(null=True, blank=True)
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True, related_name='events')
    # The reminder urgency, as a task's: 15 and up remind as high priority.
    priority = models.SmallIntegerField(default=10, validators=[MinValueValidator(0), MaxValueValidator(20)])
    location = models.CharField(max_length=256, null=True, blank=True)
    place_ref = models.UUIDField(null=True, blank=True, db_index=True)  # a Places place (no foreign key: see receivers)
    meeting_url = models.URLField(max_length=500, blank=True, default='')
    description = models.TextField(blank=True, default='')
    status = models.CharField(max_length=10, choices=STATUSES, default='confirmed')
    transparency = models.CharField(max_length=4, choices=TRANSPARENCIES, default='busy')
    visibility = models.CharField(max_length=8, choices=VISIBILITIES, default='default')
    # overrides category/calendar colour; '' = none
    colour = models.CharField(max_length=7, blank=True, default='', validators=[validate_hex])
    icon = models.CharField(max_length=24, blank=True, default='')
    tags = models.JSONField(default=list, blank=True)
    time_zone = models.CharField(max_length=64, blank=True, default='')  # repeats in this zone; "" = the calendar's
    # Recurrence (RFC 5545). Override rows point at their series with original_start.
    rrule = models.TextField(blank=True, default='')
    exdates = models.JSONField(default=list, blank=True)   # occurrence keys, "YYYY-MM-DDTHH:MM:SSZ"
    rdates = models.JSONField(default=list, blank=True)
    recurrence_end = models.DateTimeField(null=True, blank=True)  # end of the last occurrence; null = forever
    recurrence_parent = models.ForeignKey('self', on_delete=models.CASCADE, null=True, blank=True,
                                          related_name='overrides')
    original_start = models.DateTimeField(null=True, blank=True)
    sync_id = models.CharField(max_length=256, null=True, blank=True)
    custom_info = models.JSONField(default=dict, blank=True)  # what a sync keeps about the source's copy
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    objects = EventManager()

    class Meta:
        indexes = [
            models.Index(fields=['calendar', 'start_at'], name='calendar_event_cal_start'),
            models.Index(fields=['calendar', 'end_at'], name='calendar_event_cal_end'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['calendar', 'sync_id'], condition=Q(sync_id__isnull=False),
                                    name='calendar_event_cal_sync_id_uniq'),
            models.UniqueConstraint(fields=['recurrence_parent', 'original_start'],
                                    condition=Q(recurrence_parent__isnull=False),
                                    name='calendar_event_override_uniq'),
        ]

    def __str__(self):
        return f"{self.name} for {self.calendar.name}. From {str(self.start_at)} to {str(self.end_at)}"

    @property
    def public(self):
        return self.visibility == "public"

    # ------------------------------------------------ identity in expanded lists

    @property
    def is_recurring(self):
        return bool(self.rrule)

    def ident(self):
        """The id clients use: a plain uuid, or <series>:<original start> for occurrences/overrides."""
        if getattr(self, "occurrence_id", None):
            return self.occurrence_id
        if self.recurrence_parent_id and self.original_start:
            return f"{self.recurrence_parent_id}:{rec.key(self.original_start)}"
        return str(self.id)

    def series(self):
        return getattr(self, "series_id", None) or self.recurrence_parent_id or (self.id if self.rrule else None)

    # ------------------------------------------------ derived fields

    @classmethod
    def from_db(cls, db, field_names, values):
        inst = super().from_db(db, field_names, values)
        inst._loaded = {f: inst.__dict__.get(f) for f in _SNAPSHOT}
        return inst

    def _coerce(self, value, tz):
        if value is None or value == "":
            return None
        if isinstance(value, str):
            return rec.parse_moment(value, tz)
        if isinstance(value, _dt.datetime):
            return value.replace(tzinfo=tz) if value.tzinfo is None else value
        if isinstance(value, _dt.date):
            return rec.local_midnight(value, tz)
        return value

    def normalize(self, category_cache=None):
        """Keep the derived columns consistent: all-day dates ↔ datetimes, a timed event's kind ↔ its end,
        deadline transparency, recurrence_end and the category."""
        cal = self.calendar
        tz = cal.tz
        loaded = getattr(self, "_loaded", None)
        self.start_at = self._coerce(self.start_at, tz)
        self.end_at = self._coerce(self.end_at, tz)
        for f in ("start_on", "end_on"):
            v = getattr(self, f)
            if isinstance(v, str):
                setattr(self, f, _dt.date.fromisoformat(v[:10]) if v else None)
            elif isinstance(v, _dt.datetime):
                setattr(self, f, v.date())

        # A timed event's kind follows its end (none = a deadline) unless the kind itself was changed.
        explicit = (self.kind != loaded["kind"]) if loaded else (self.kind != "event")
        if not explicit and self.kind != "all_day":
            self.kind = "deadline" if self.end_at is None else "event"

        if self.kind == "all_day":
            dt_changed = loaded is None or (self.start_at, self.end_at) != (loaded["start_at"], loaded["end_at"])
            d_changed = loaded is None or (self.start_on, self.end_on) != (loaded["start_on"], loaded["end_on"])
            if not (self.start_on and (d_changed or not dt_changed or self.start_at is None)):
                if self.start_at is None:
                    raise ValueError("An all-day event needs a start")
                self.start_on = self.start_at.astimezone(tz).date()
                if self.end_at is not None:
                    el = self.end_at.astimezone(tz)
                    self.end_on = el.date() if el.time() == _dt.time() else el.date() + _dt.timedelta(days=1)
                else:
                    self.end_on = None
            if not self.end_on or self.end_on <= self.start_on:
                self.end_on = self.start_on + _dt.timedelta(days=1)
            self.start_at = rec.local_midnight(self.start_on, tz)
            self.end_at = rec.local_midnight(self.end_on, tz)
        else:
            self.start_on = self.end_on = None
            if self.kind == "deadline":
                self.end_at = None
                if self._state.adding and self.transparency == "busy":
                    self.transparency = "free"  # deadlines never block availability by default
            elif self.end_at is None:
                self.end_at = self.start_at + _dt.timedelta(hours=1)

        if self.recurrence_parent_id:
            self.rrule = ""
        self.recurrence_end = rec.recurrence_end(self, rec.event_zone(self)) if self.rrule else None

        if self.category_id is None:
            self.category = Category.default_for(cal.owner_id, category_cache)

    def save(self, *args, **kwargs):
        self.normalize()
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {
                "updated_at", "kind", "start_at", "end_at", "start_on", "end_on", "recurrence_end", "category",
                "transparency", "rrule"}
        loaded = getattr(self, "_loaded", None)
        moved_from = loaded.get("calendar_id") if loaded else None
        if kwargs.get("update_fields") is not None and not {"calendar", "calendar_id"} & set(kwargs["update_fields"]):
            moved_from = None
        super().save(*args, **kwargs)
        if moved_from is not None and moved_from != self.calendar_id and self.rrule:
            # A series moved to another calendar takes its changed occurrences along: they're
            # listed with the series, and roles/colours come from their own calendar.
            ow = Event.objects.filter(recurrence_parent=self)
            if Calendar.objects.filter(id=moved_from).values_list("owner_id", flat=True).first() != self.calendar.owner_id:
                ow.update(calendar_id=self.calendar_id, category_id=self.category_id)
            else:
                ow.update(calendar_id=self.calendar_id)
        self._loaded = {f: self.__dict__.get(f) for f in _SNAPSHOT}

    def display_colour(self, member_colour='', masked=False):
        """event colour → category colour → your colour for the calendar → calendar colour. A private event
        shown only as busy (masked) takes the calendar's: its own or its category's colour could tell what it is."""
        if masked:
            return member_colour or self.calendar.colour
        cat = self.category if self.category_id else None
        return self.colour or (cat.colour if cat else "") or member_colour or self.calendar.colour

class EventReminder(models.Model):
    """Per-event reminder leads; when an event has any, they replace the global
    Settings lead for it (for every member who hasn't muted the calendar)."""
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='reminders')
    minutes_before = models.PositiveIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['event', 'minutes_before'], name='calendar_eventreminder_uniq')]
        ordering = ['-minutes_before']


class Attendee(models.Model):
    RSVP = (('needs_action', 'Needs action'), ('accepted', 'Accepted'), ('declined', 'Declined'),
            ('tentative', 'Tentative'))
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='attendees')
    contact_ref = models.UUIDField(null=True, blank=True, db_index=True)  # a Contacts contact (see receivers)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    name = models.CharField(max_length=200, blank=True, default='')
    email = models.EmailField(max_length=254, blank=True, default='')
    rsvp = models.CharField(max_length=12, choices=RSVP, default='needs_action')
    is_organizer = models.BooleanField(default=False)

    class Meta:
        ordering = ['-is_organizer', 'name', 'id']


class Settings(models.Model):
    """A person's automatic calendar reminders (apps.calendar.reminders). 0 minutes = off."""
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='calendar_settings')
    event_minutes = models.PositiveIntegerField(default=15)       # before timed events start
    deadline_minutes = models.PositiveIntegerField(default=1440)  # before deadlines
    daily_agenda = models.BooleanField(default=False)             # a morning summary of the day
    agenda_time = models.TimeField(default=_dt.time(7, 30))
    deadlines_to_tasks = models.BooleanField(default=False)       # copy upcoming deadlines into the Tasks Inbox

    class Meta:
        verbose_name_plural = 'settings'

    def __str__(self):
        return f"Calendar settings for {self.user.username}"

    @classmethod
    def for_user(cls, user):
        return cls.objects.get_or_create(user=user)[0]
