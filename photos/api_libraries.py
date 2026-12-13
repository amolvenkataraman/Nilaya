"""/api/v2/photos/libraries...: the libraries you see, and managing them (Photos › Libraries). A library is an
Album whose folder (Album.location) holds photos or screenshots, with an Ingest folder that new files arrive in.

- The photo libraries you see, and showing or hiding them in the timeline and stats (the sidebar's Libraries).
- Making one (staff, from a signed-in browser): a folder under PHOTOS_ROOT (signed URLs
  are paths under it) that no other library uses, nor sits inside or holds one. The folder picker browses only
  there. A path from the browser is relative to PHOTOS_ROOT and checked one part at a time: no "." or "..", no
  hidden folders and no symlinks (a link could lead out of PHOTOS_ROOT, or give a library's folder a second name).
  The last part may be new: it is made, with its Ingest folder. The picker says which folders are taken and why, and
  how many files a folder already holds (only what arrives in Ingest is imported). Album.location is unique, so two
  admins adding the same folder at once get a 409 rather than two libraries.
- "Screenshots go to" (the photo library's owner): the screenshot library its screenshots are sent to
  (Album.screenshots_to, photos.screenshots.ingest), or none."""

import os
import stat
from typing import Literal, Optional

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404
from ninja import Field, Router, Schema
from ninja.errors import HttpError
from ninja.security import django_auth

from . import cache as photo_cache
from . import hidden as hidden_mode
from .api_common import LibraryOut
from .indeximg import ingest_folder
from .models import PHOTOS, SCREENSHOTS, Album, Album_Subscriber, Photo

router = Router(tags=["photos"])
LISTED = 500  # subfolders listed per folder
COUNTED, WALKED = 1000, 200  # the picker counts a folder's files up to this many, in at most this many folders
ROLES = ("owner", "editor", "viewer")


@router.get("/libraries", response=list[LibraryOut], summary="Library albums (camera folders) you can see")
def libraries(request):
    subs = list(Album_Subscriber.objects.filter(user=request.user).select_related("album").order_by("album__name"))
    ids = sorted(s.album_id for s in subs)
    # Photo counts scan each library: cached (invalidated on photo changes); roles and switches are live.
    # Hidden photos only count in show-hidden mode (which is never cached).
    counts = photo_cache.cached(request, "library-counts", lambda: dict(
        hidden_mode.visible(Photo.objects.filter(album_id__in=ids), request)
        .values_list("album_id").annotate(n=Count("id")).order_by()), ids)
    return [{"id": s.album_id, "name": s.album.name, "role": ROLES[s.subscribe_type],
             "visible": s.visible, "count": counts.get(s.album_id, 0), "faces": s.album.faces} for s in subs]


class LibraryPatch(Schema):
    visible: Optional[bool] = None  # yours: shown in the timeline and stats (Sources)
    faces: Optional[bool] = None  # the library's: faces looked for in it (owners and editors); off deletes them


@router.patch("/libraries/{int:album_id}",
              summary="Show or hide a library in the timeline and stats (Sources); "
                      "switch its face scanning (owners and editors)")
def update_library(request, album_id: int, payload: LibraryPatch):
    from . import people
    sub = get_object_or_404(Album_Subscriber.objects.select_related("album"), user=request.user, album_id=album_id)
    faces = payload.faces is not None and payload.faces != sub.album.faces
    if faces and sub.subscribe_type not in (0, 1):
        raise HttpError(403, "Only the library's owners and editors can switch its face scanning")
    if payload.visible is not None:
        sub.visible = payload.visible
        sub.save(update_fields=["visible"])
    if faces:
        with transaction.atomic():
            people.switch(sub.album, payload.faces)
    return {"id": album_id, "visible": sub.visible, "faces": sub.album.faces}


@router.post("/libraries/{int:album_id}/only", summary="Show only this library")
def only_library(request, album_id: int):
    sub = get_object_or_404(Album_Subscriber, user=request.user, album_id=album_id)
    Album_Subscriber.objects.filter(user=request.user).exclude(id=sub.id).update(visible=False)
    sub.visible = True
    sub.save(update_fields=["visible"])
    return {"id": album_id, "visible": True}


# ---------------------------------------------------------------- managing them


class BadFolder(ValueError):
    pass


def folder(rel, new_ok=False):
    """The absolute folder (ending in /) for `rel`, relative to PHOTOS_ROOT. Raises BadFolder for a part that is
    ".", "..", hidden, a symlink or not a folder; or that doesn't exist, except the last when `new_ok`."""
    root = settings.PHOTOS_ROOT
    parts = [p for p in rel.split("/") if p]
    path = root
    for i, part in enumerate(parts):
        if part.startswith(".") or "\0" in part or len(part) > 255:
            raise BadFolder(f"“{part}” can't be a library folder's name")
        path = os.path.join(path, part)
        try:
            mode = os.lstat(path).st_mode
        except FileNotFoundError:
            if new_ok and i == len(parts) - 1:
                break
            raise BadFolder(f"There is no folder {'/'.join(parts[:i + 1])}") from None
        if not stat.S_ISDIR(mode):  # a symlink isn't one either: lstat doesn't follow it
            raise BadFolder(f"{'/'.join(parts[:i + 1])} isn't a folder (links aren't followed)")
    if len(path) >= Album._meta.get_field("location").max_length:
        raise BadFolder("That folder's path is too long for a library")
    real, base = os.path.realpath(path), os.path.realpath(root)
    if real != base and not real.startswith(base + os.sep):  # can't happen after the checks above; never trusted
        raise BadFolder("Outside the libraries' folder")
    return os.path.join(path, "")


def _relative(location):
    """A library folder relative to PHOTOS_ROOT ("Phone/")."""
    return location.removeprefix(settings.PHOTOS_ROOT)


def _used():
    """{folder relative to PHOTOS_ROOT ("Phone/"): library name} of every library, either kind."""
    return {_relative(loc): name for loc, name in Album.objects.values_list("location", "name")
            if loc.startswith(settings.PHOTOS_ROOT)}


def why_not(rel, used):
    """Why the folder `rel` ("a/b/", "" for PHOTOS_ROOT) can't hold a new library, or None when it can."""
    if not rel:
        return "Every library lives in here: choose or make a folder inside it"
    for there, name in used.items():
        if rel == there:
            return f"{name} uses this folder"
        if rel.startswith(there):
            return f"Inside {name}'s folder"
        if there.startswith(rel):
            return f"Holds {name}'s folder"
    return None


def files_in(path):
    """(files, more): how many files the folder at `path` already holds, at any depth but not in its Ingest folder,
    nor hidden ones or links; `more` when it stopped counting (COUNTED files, or WALKED folders looked in)."""
    files, todo, walked, ingest = 0, [path], 0, ingest_folder(path)
    while todo and files < COUNTED and walked < WALKED:
        walked += 1
        try:
            with os.scandir(todo.pop()) as it:
                for e in it:
                    if e.name.startswith("."):
                        continue
                    if e.is_dir(follow_symlinks=False):
                        if e.path != ingest:
                            todo.append(e.path)
                    elif e.is_file(follow_symlinks=False):
                        files += 1
        except OSError:  # unreadable: nothing to count there
            pass
    return min(files, COUNTED), bool(todo) or files >= COUNTED


class FolderOut(Schema):
    name: str
    library: Optional[str] = None  # the library using it, if any
    why_not: Optional[str] = None  # why a library can't go in it (None: it can)


class FoldersOut(Schema):
    base: str                 # PHOTOS_ROOT on the server
    path: str                 # this folder, relative to base ("" or ending in /)
    why_not: Optional[str]    # why a library can't go here (None: it can)
    files: int                # files already in it, outside Ingest: a new library doesn't import them (files_in)
    files_more: bool          # it holds more than that
    folders: list[FolderOut]  # subfolders, by name (at most LISTED)
    more: bool                # there were more than that


def _staff(request):
    if not request.user.is_staff:
        raise HttpError(403, "Only the server's admins can add libraries")


@router.get("/libraries/folders", response=FoldersOut, auth=django_auth,
            summary="Folders a new library could use, under the libraries' folder (staff, browser only)")
def library_folders(request, path: str = ""):
    _staff(request)
    try:
        here = folder(path)
    except BadFolder as e:
        raise HttpError(400, str(e)) from None
    rel, used = _relative(here), _used()
    try:
        with os.scandir(here) as it:
            names = sorted((e.name for e in it if not e.name.startswith(".") and e.is_dir(follow_symlinks=False)),
                           key=str.casefold)
    except OSError:
        raise HttpError(400, "That folder can't be read") from None
    problem = why_not(rel, used)
    files, files_more = files_in(here) if rel and not problem else (0, False)
    return {"base": settings.PHOTOS_ROOT, "path": rel, "why_not": problem, "files": files, "files_more": files_more,
            "more": len(names) > LISTED,
            "folders": [{"name": n, "library": used.get(f"{rel}{n}/"), "why_not": why_not(f"{rel}{n}/", used)}
                        for n in names[:LISTED]]}


class ManagedLibraryOut(Schema):
    id: int
    name: str
    kind: Literal["photos", "screenshots"]
    role: Literal["owner", "editor", "viewer"]
    folder: str                    # relative to the libraries' folder
    count: int                     # photos or screenshots, hidden ones too
    screenshots_to: Optional[int]  # a photo library's: the screenshot library its screenshots go to


class LibrariesOut(Schema):
    base: Optional[str]  # the libraries' folder on the server: only for those who may add libraries (staff)
    libraries: list[ManagedLibraryOut]


def _managed(subs):
    counts = dict(Photo.all_kinds.filter(album_id__in=[s.album_id for s in subs]).values_list("album_id")
                  .annotate(n=Count("id")).order_by())
    return [{"id": s.album_id, "name": s.album.name, "kind": s.album.kind, "role": ROLES[s.subscribe_type],
             "folder": _relative(s.album.location), "count": counts.get(s.album_id, 0),
             "screenshots_to": s.album.screenshots_to_id} for s in subs]


@router.get("/libraries/manage", response=LibrariesOut,
            summary="Your libraries of either kind, with their folders and where their screenshots go")
def manage_libraries(request):
    subs = list(Album_Subscriber.all_kinds.filter(user=request.user).select_related("album").order_by("album__name"))
    return {"base": settings.PHOTOS_ROOT if request.user.is_staff else None, "libraries": _managed(subs)}


class LibraryIn(Schema):
    name: str = Field(..., min_length=1, max_length=64)
    kind: Literal["photos", "screenshots"] = PHOTOS
    path: str = Field(..., max_length=1024)  # relative to the libraries' folder; its last part may be new
    screenshots_to: Optional[int] = None     # a photo library's: a screenshot library you own or edit


def _screenshot_library(user, library_id):
    """The screenshot library `library_id` that `user` owns or edits, or a 400."""
    target = Album.objects.filter(kind=SCREENSHOTS, id=library_id, users_subscribed__user=user,
                                  users_subscribed__subscribe_type__in=(0, 1)).first()
    if target is None:
        raise HttpError(400, "That isn't a screenshot library you own or edit")
    return target


@router.post("/libraries", response={201: ManagedLibraryOut}, auth=django_auth,
             summary="Add a library in a folder no other library uses; you own it (staff, browser only)")
def add_library(request, payload: LibraryIn):
    _staff(request)
    name = payload.name.strip()
    if not name:
        raise HttpError(400, "Give the library a name")
    try:
        location = folder(payload.path, new_ok=True)
        problem = why_not(_relative(location), _used())
        if problem:
            raise BadFolder(problem)
    except BadFolder as e:
        raise HttpError(400, str(e)) from None
    target = None
    if payload.screenshots_to is not None:
        if payload.kind != PHOTOS:
            raise HttpError(400, "Only a photo library sends its screenshots elsewhere")
        target = _screenshot_library(request.user, payload.screenshots_to)
    os.makedirs(ingest_folder(location), exist_ok=True)  # the folder too, when it's new
    try:
        with transaction.atomic():
            album = Album.objects.create(name=name, owner=request.user, location=location, kind=payload.kind,
                                         screenshots_to=target)
            sub = Album_Subscriber.all_kinds.create(album=album, user=request.user, subscribe_type=0)
    except IntegrityError:  # another admin added a library in this folder since the check (Album.location is unique)
        raise HttpError(409, "Another library was just added in that folder") from None
    return 201, _managed([sub])[0]


class ScreenshotsToIn(Schema):
    library_id: Optional[int] = None  # a screenshot library you own or edit; None: screenshots stay photos


@router.put("/libraries/{int:album_id}/screenshots-to", response=ManagedLibraryOut,
            summary="Where a photo library's screenshots go: one of your screenshot libraries, or nowhere (owner)")
def set_screenshots_to(request, album_id: int, payload: ScreenshotsToIn):
    sub = get_object_or_404(Album_Subscriber.objects.select_related("album"), user=request.user, album_id=album_id,
                            subscribe_type=0)  # photo libraries only (the default manager)
    target = payload.library_id
    sub.album.screenshots_to = None if target is None else _screenshot_library(request.user, target)
    sub.album.save(update_fields=["screenshots_to"])
    return _managed([sub])[0]
