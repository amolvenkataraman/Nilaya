"""Canonical IANA names for time zones that go into SQL.

Many zone names are aliases (links) of another: Canada/Eastern of America/Toronto, US/Eastern of America/New_York.
Python knows them all, but PostgreSQL reads its time zones from the system's tz data, and newer systems (Debian 13
on) keep the old aliases in an optional package. So a zone name handed to PostgreSQL (AT TIME ZONE, Django's date
functions, the photo views) is its canonical name: same rules, always known. Names shown to people are untouched.
No Django imports: settings uses it.
"""

import functools
from importlib.resources import files
from zoneinfo import ZoneInfo


@functools.cache
def _links() -> dict:
    """alias → canonical name, from the tzdata package's tzdata.zi ("L <target> <alias>" lines)."""
    out = {}
    try:
        text = files("tzdata").joinpath("zoneinfo", "tzdata.zi").read_text()
    except (OSError, ModuleNotFoundError):
        return out
    for line in text.splitlines():
        if line.startswith("L "):
            _, target, alias = line.split()[:3]
            out[alias] = target
    return out


def canonical(name: str) -> str:
    """The canonical name of a zone ('Canada/Eastern' → 'America/Toronto'); any other name unchanged."""
    return _links().get(name, name)


def for_sql(tz) -> ZoneInfo:
    """A ZoneInfo (or name) as the ZoneInfo of its canonical name, for Django's Trunc/Extract(tzinfo=...)."""
    name = getattr(tz, "key", None) or str(tz)
    return ZoneInfo(canonical(name))
