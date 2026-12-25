"""/api/v3/photos/search: free-text photo search (see photos/search.py for the rules).

Same paging and items as /timeline, plus how the query was read:
- interpreted: [{type, kind, value, label, span, typo, detail}]; span = [first, last+1] indices into q.split(),
  so a client removes a term by dropping those words from q;
- unmatched: words nothing understood (ignored);
- count: matching photos and videos on the first page (capped at COUNT_CAP, then count_capped is true).
"""

import datetime
import uuid
from typing import Optional

from django.db.models import Q
from django.utils import timezone
from ninja import Router, Schema

from nilaya.users import preferences

from . import cache as photo_cache
from . import hidden as hidden_mode
from . import search
from .days import photo_day
from .models import BROKEN_GPS, Album, AlbumPhoto, FacePerson, Favourite, LibraryMember, Photo, with_contacts

router = Router(tags=["photos"])

COUNT_CAP = 10000


class TermOut(Schema):
    type: str
    kind: str
    value: str
    label: str
    span: list[int]
    typo: Optional[str] = None
    detail: Optional[str] = None


def _schemas():
    from .api import PhotoOut

    class SearchOut(Schema):
        items: list[PhotoOut]
        next_before: Optional[datetime.datetime]
        next_before_id: Optional[uuid.UUID] = None
        interpreted: list[TermOut]
        unmatched: list[str]
        count: Optional[int] = None
        count_capped: bool = False

    return SearchOut


def vocab(request):
    """The library's places and cameras, from the cached browse lists (no extra scans when they're warm)."""
    from . import browse
    from .api import library

    def lists():
        def items(cat):
            return photo_cache.cached(request, "browse", lambda: browse.browse_items(
                library(request.user, request, listing=True), cat), cat)
        return search.build_vocab(items("cities"), items("countries"), items("cameras"))
    return photo_cache.cached(request, "search-vocab", lists)


def names(request):
    albums = (Album.objects.filter(Q(owner=request.user) | Q(members__user=request.user))
              .distinct().values_list("id", "name"))
    libs = LibraryMember.objects.filter(user=request.user).values_list("library_id", "library__name")
    people = with_contacts(list(FacePerson.objects.filter(owner=request.user).exclude(name="", contact_ref=None)))
    found = [(p.id, p.label, [p.contact.first_name, p.contact.nickname] if p.contact else []) for p in people if p.label]
    return search.names_vocab(list(albums), list(libs), found)


def _named(terms):
    """The libraries and shared albums the query names (sorted ids): they narrow what it searches."""
    libs = sorted({i for t in terms if t.type == "library" for i in t.data["ids"]})
    albums = sorted({str(i) for t in terms if t.type == "album" for i in t.data["ids"]})
    return libs, albums


def base_queryset(request, terms):
    """Photos the user may see: their visible libraries; a named library (even if switched off in Sources);
    a named shared album (its photos, from any library)."""
    from .api import library
    libs, albums = _named(terms)
    qs = library(request.user, request).filter(library_id__in=libs) if libs else None
    if albums:
        inside = Q(id__in=AlbumPhoto.objects.filter(album_id__in=albums).values("photo_id"))
        qs = qs.filter(inside) if qs is not None else hidden_mode.visible(Photo.objects.filter(inside), request)
    return qs if qs is not None else library(request.user, request, listing=True)


@router.get("", response=_schemas(), summary="Search photos by person, place, object, camera, date, type, album, caption; newest first")
def search_photos(request, q: str = "", before: Optional[datetime.datetime] = None,
                  before_id: Optional[uuid.UUID] = None, limit: int = 120):
    from .api import _page, library
    tz = preferences.zone(request.user)
    v = vocab(request)
    from nilaya.geo.places import resolve, term_box

    def has_photos(box):  # same-named places: the one with photos of yours
        s, w, n, e = box
        return library(request.user, request).filter(latitude__range=(s, n), longitude__range=(w, e)).exists()

    def place(phrase):
        found = resolve(phrase, prefer=has_photos)
        # One plain word ("sunset", "presidio") that only names a place you have no photos at is a word, not a place.
        if found and " " not in phrase.strip() and (box := term_box(found[0])) and not has_photos(box):
            return None
        return found
    # Date words read the user's day: at 1:30 am with days starting at 5, "today" is still yesterday's date.
    day_start = preferences.day_offset(request.user)
    now = timezone.localtime(timezone.now(), tz) - day_start
    terms, unmatched = search.parse(
        q[:200], v, now, names(request), places=place,
        captioned=lambda word: search.captioned([word]).filter(id__in=library(request.user, request).values("id")).exists())
    if q.strip() and not terms:  # nothing understood: say so rather than showing everything
        return {"items": [], "next_before": None, "interpreted": [], "unmatched": unmatched, "count": 0}
    for t in terms:  # a stored place that is a lake or sea ("San Francisco Bay"): search it as water, on or near it
        if t.type == "place" and "id" not in t.data and len(t.data.get("cities", ())) == 1 and not t.data.get("countries"):
            found = place(t.label)
            if found and "water" in found[0] and found[1].casefold() == t.label.casefold():
                t.data = found[0]
                t.detail = "water"
    base = base_queryset(request, terms)
    for t in terms:  # a lake or sea: the photos taken on or near it, found with placewise (cached per library)
        if t.type == "place" and "water" in t.data:
            from nilaya.geo.places import ids_on_or_near_water
            found = lambda t=t: ids_on_or_near_water(base.exclude(BROKEN_GPS), t.data)  # noqa: E731
            # Per searched set: a named library or album narrows `base` (the per-spot answers behind it are shared).
            t.data["ids"] = photo_cache.cached(request, "water:v2", found, t.data["id"], _named(terms))
    qs = base.filter(search.filters(terms, v["city_countries"], day_start, photo_day(request.user, tz)))
    if any(t.value == "favourite" for t in terms if t.type == "media"):
        qs = qs.filter(id__in=Favourite.objects.filter(user=request.user).values("photo_id"))
    page = _page(qs, before, limit, before_id, user=request.user)
    count = None
    if not before and not before_id:
        count = qs.exclude(date_taken__isnull=True).order_by()[:COUNT_CAP + 1].count()
    return {**page, "interpreted": [t.out() for t in terms], "unmatched": unmatched,
            "count": min(count, COUNT_CAP) if count is not None else None,
            "count_capped": bool(count and count > COUNT_CAP)}
