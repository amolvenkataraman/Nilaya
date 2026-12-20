"""Per-account preferences: User.preferences holds only what the user changed; `Preferences` gives every
setting its type and default, so adding one is a line here and a control in Settings (no migration).

A setting that has to be filtered across users in SQL gets its own column instead (the time zone; the automatic
reminders in each app's Settings, which the reminder workers query). Looks-only choices that belong to
one browser (theme, density, sidebar state) stay in that browser."""

import datetime
from typing import Literal, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ninja import Field, Schema
from pydantic import field_validator

Weekday = Literal[0, 1, 2, 3, 4, 5, 6]  # 0 = Sunday, as JavaScript's Date.getDay()


class QuietHours(Schema):
    """Pushes to phone, web and other channels wait until `end`; the in-app list still gets them at once."""
    enabled: bool = False
    start: datetime.time = datetime.time(22, 0)
    end: datetime.time = datetime.time(7, 0)


class Preferences(Schema):
    week_start: Literal[0, 1] = 0  # Sunday or Monday
    # When a new day begins for photos and habits: 05:00 puts a 1:30 am photo on the day before (late nights).
    day_starts_at: datetime.time = datetime.time(5, 0)
    time_format: Literal["auto", "12h", "24h"] = "auto"  # auto = the browser's language
    date_format: Literal["auto", "mdy", "dmy", "ymd"] = "auto"
    units: Literal["both", "km", "mi"] = "both"  # distances
    work_days: list[Weekday] = Field(default_factory=lambda: [1, 2, 3, 4, 5])
    work_start: datetime.time = datetime.time(9, 0)
    work_end: datetime.time = datetime.time(17, 0)
    quiet_hours: QuietHours = Field(default_factory=QuietHours)

    @field_validator("day_starts_at")
    @classmethod
    def _morning(cls, v):
        if v.hour >= 12 or v.second or v.minute % 15:
            raise ValueError("pick a quarter hour between midnight and noon")
        return v

    @field_validator("work_days")
    @classmethod
    def _days(cls, v):
        return sorted(set(v))


class PreferencesPatch(Schema):
    """Only the settings sent change; null puts one back to its default."""
    week_start: Optional[Literal[0, 1]] = None
    day_starts_at: Optional[datetime.time] = None
    time_format: Optional[Literal["auto", "12h", "24h"]] = None
    date_format: Optional[Literal["auto", "mdy", "dmy", "ymd"]] = None
    units: Optional[Literal["both", "km", "mi"]] = None
    work_days: Optional[list[Weekday]] = None
    work_start: Optional[datetime.time] = None
    work_end: Optional[datetime.time] = None
    quiet_hours: Optional[QuietHours] = None


DEFAULTS = Preferences()


def of(user) -> Preferences:
    """The user's preferences over the defaults. A stored value that no longer validates (a setting whose choices
    changed) falls back to its default instead of failing the request."""
    saved = getattr(user, "preferences", None) or {}
    if not saved:
        return DEFAULTS
    try:
        return Preferences(**saved)
    except ValueError:
        ok = {}
        for key, value in saved.items():
            try:
                Preferences(**{key: value})
                ok[key] = value
            except ValueError:
                pass
        return Preferences(**ok)


def update(user, patch: PreferencesPatch) -> Preferences:
    """Apply the sent settings (validated together, so work_end vs work_start is checked) and store only what
    differs from the defaults."""
    sent = patch.model_dump(exclude_unset=True)
    merged = {**of(user).model_dump(), **{k: v for k, v in sent.items() if v is not None}}
    for key in (k for k, v in sent.items() if v is None):
        merged[key] = DEFAULTS.model_dump()[key]
    prefs = Preferences(**merged)
    if prefs.work_end <= prefs.work_start:
        raise ValueError("Working hours must end after they start")
    defaults = DEFAULTS.model_dump(mode="json")
    user.preferences = {k: v for k, v in prefs.model_dump(mode="json").items() if v != defaults[k]}
    user.save(update_fields=["preferences"])
    return prefs


# ---------------------------------------------------------------- the user's day

# Every time zone in Nilaya is a ZoneInfo from here: a person's (zone), a calendar's or an event's (zone_named).

def valid_zone(name) -> bool:
    try:
        ZoneInfo(name)
        return True
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        return False


def zone_named(name=None) -> ZoneInfo:
    """The zone with this IANA name; the server's (settings.TIME_ZONE) when it's blank or unknown, else UTC.
    Not cached here: ZoneInfo keeps its own instances, and the fallback follows settings."""
    from django.conf import settings
    for n in (name, settings.TIME_ZONE):
        if n and valid_zone(n):
            return ZoneInfo(n)
    return ZoneInfo("UTC")


def zone(user) -> ZoneInfo:
    """The user's time zone; the server's when theirs is blank or unknown."""
    return zone_named(getattr(user, "time_zone", "") or None)


def aware(value, tz):
    """A datetime sent without a zone, as local time in `tz` (comparing a zoneless one with stored times would
    fail); anything else as it is. Tasks read zoneless times in the person's zone, events in their calendar's."""
    if isinstance(value, datetime.datetime) and value.tzinfo is None:
        return value.replace(tzinfo=tz)
    return value


def local_date(user, now: Optional[datetime.datetime] = None) -> datetime.date:
    """Today's date where the user is, midnight to midnight: for dates people pick (a visit, a call, a birthday,
    keep-in-touch due dates). today() is their *day* instead, which begins at their day start (habits, photos)."""
    from django.utils import timezone
    return timezone.localtime(now or timezone.now(), zone(user)).date()


def day_offset(user) -> datetime.timedelta:
    """How far after midnight the user's day begins (05:00 → 5 h)."""
    t = of(user).day_starts_at
    return datetime.timedelta(hours=t.hour, minutes=t.minute)


def local_day(user, when: datetime.datetime, tz) -> datetime.date:
    """The day `when` belongs to for this user: its local time in `tz`, less the day start (1:30 am → yesterday)."""
    return (when.astimezone(tz) - day_offset(user)).date()


def today(user, tz, now: Optional[datetime.datetime] = None) -> datetime.date:
    from django.utils import timezone
    return local_day(user, now or timezone.now(), tz)


def localize(tz, naive: datetime.datetime) -> datetime.datetime:
    """A local wall-clock time in `tz` as an aware datetime. A time a DST change skips or repeats takes the offset
    before the change (fold 0). Aware datetimes in one ZoneInfo subtract and compare by wall clock: convert to UTC
    before measuring a span."""
    return naive.replace(tzinfo=tz)


def day_bounds(user, day: datetime.date, tz, days: int = 1) -> tuple[datetime.datetime, datetime.datetime]:
    """[start, end) of `day` (and the `days - 1` after it) as aware datetimes: from the day start on that date to
    the day start after the last one, in local time (so DST days are 23 or 25 hours)."""
    start = datetime.datetime.combine(day, datetime.time()) + day_offset(user)
    return localize(tz, start), localize(tz, start + datetime.timedelta(days=days))


def midnight_bounds(day: datetime.date, tz, days: int = 1) -> tuple[datetime.datetime, datetime.datetime]:
    """Like day_bounds, but midnight to midnight: calendar and task dates don't move with the day start. Adding
    hours to a local midnight instead is an hour off across a DST change."""
    start = datetime.datetime.combine(day, datetime.time())
    return localize(tz, start), localize(tz, start + datetime.timedelta(days=days))


def first_weekday(user) -> int:
    """The weekday the user's weeks begin on, as Python counts them (Monday = 0, Sunday = 6)."""
    return 6 if of(user).week_start == 0 else 0


def week_of(day: datetime.date, first: int) -> datetime.date:
    """The first day of the week `day` is in, for weeks beginning on weekday `first` (Monday = 0)."""
    return day - datetime.timedelta(days=(day.weekday() - first) % 7)
