"""/api/v3/photos/albums: shared albums (create, edit, cover, members, photos in them)."""

import datetime
import uuid
from typing import Literal, Optional

from django.db.models import Count, F, Max, Min, OuterRef, Q, Subquery, Sum, UUIDField
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from ninja import Field, Router, Schema
from ninja.errors import HttpError

from nilaya.sdk.text import plain

from . import hidden as hidden_mode
from .api_common import AlbumOut, IdsIn, PageOut, _page, library
from .models import PHOTO, Album, Photo

router = Router()  # tags come from photos.api.router


def _album_totals(request):
    """count and size_kb of a shared album (OuterRef "pk") as subqueries: joining photos and members in one
    query multiplied the size by the number of members. Hidden photos count only in show-hidden mode.
    The join to the photo doesn't go through Photo.objects, so photo__trashed_at leaves Trash out and photo__kind says
    photos only (screenshots can't be added to an album, and leave every album when moved: this is the second lock)."""
    from .models import AlbumPhoto
    rows = hidden_mode.visible(AlbumPhoto.objects.filter(album=OuterRef("pk"), photo__kind=PHOTO,
                                                         photo__trashed_at=None), request, prefix="photo__") \
        .order_by().values("album")
    return {"count": Coalesce(Subquery(rows.annotate(n=Count("id")).values("n")), 0),
            "videos": Coalesce(Subquery(rows.annotate(n=Count("id", filter=Q(photo__video=True))).values("n")), 0),
            "size_kb": Coalesce(Subquery(rows.annotate(s=Sum("photo__size_total_kb")).values("s")), 0),
            "first": Subquery(rows.annotate(d=Min("photo__date_taken")).values("d")),
            "last": Subquery(rows.annotate(d=Max("photo__date_taken")).values("d"))}


def cover_id(album="pk"):
    """A shared album's cover (album id from OuterRef(album)) as a subquery: the chosen cover while it's still in
    the album and not hidden (or in Trash), else the newest photo that isn't. Covers never show hidden photos, even in
    show-hidden mode: the album's members see the same cover."""
    from django.db.models.functions import Coalesce

    from .models import AlbumPhoto
    shown = AlbumPhoto.objects.filter(album=OuterRef(album), photo__hidden=False, photo__kind=PHOTO,
                                      photo__trashed_at=None)
    chosen = shown.filter(photo_id=OuterRef("cover_photo_id")).values("photo_id")[:1]
    newest = shown.order_by(F("photo__date_taken").desc(nulls_last=True)).values("photo_id")[:1]
    return Coalesce(Subquery(chosen), Subquery(newest), output_field=UUIDField())


def album_cover(album):
    """One shared album's cover Photo (see cover_id), or None when it has no photos to show."""
    pid = Album.objects.filter(pk=album.pk).annotate(c=cover_id()).values_list("c", flat=True).first()
    return Photo.objects.select_related("library").filter(id=pid).first() if pid else None


@router.get("/albums", response=list[AlbumOut], summary="Shared albums you own or were added to")
def albums(request):
    qs = list(Album.objects.filter(Q(owner=request.user) | Q(members__user=request.user))
              .distinct().select_related("owner").annotate(cover_id=cover_id(), **_album_totals(request))
              .order_by("name"))
    covers = Photo.objects.select_related("library").in_bulk({a.cover_id for a in qs if a.cover_id})
    return [{"id": a.id, "name": a.name, "description": a.description, "public": a.public,
             "mine": a.owner_id == request.user.id, "owner": a.owner.username, "count": a.count,
             "videos": a.videos, "size_kb": a.size_kb or 0, "first": a.first, "last": a.last,
             "cover": covers.get(a.cover_id)} for a in qs]


class AlbumIn(Schema):
    name: str = Field(..., min_length=1, max_length=64)
    description: str = ""
    public: bool = False


class AlbumPatch(Schema):
    name: Optional[str] = Field(None, min_length=1, max_length=64)
    description: Optional[str] = None
    public: Optional[bool] = None
    cover_photo_id: Optional[uuid.UUID] = None


class MemberIn(Schema):
    username: str
    role: Literal["editor", "viewer"] = "viewer"


class MemberPatch(Schema):
    role: Literal["editor", "viewer"]


def _album_out(a, request):
    photos = Photo.objects.filter(album_entries__album=a)
    agg = hidden_mode.visible(photos, request).aggregate(  # same as /albums
        n=Count("id"), videos=Count("id", filter=Q(video=True)), size=Sum("size_total_kb"),
        first=Min("date_taken"), last=Max("date_taken"))
    return {"id": a.id, "name": a.name, "description": a.description, "public": a.public,
            "mine": a.owner_id == request.user.id, "owner": a.owner.username, "count": agg["n"],
            "videos": agg["videos"], "size_kb": agg["size"] or 0, "first": agg["first"], "last": agg["last"],
            "cover": album_cover(a)}


def _own_album(user, album_id):
    return get_object_or_404(Album, id=album_id, owner=user)


@router.post("/albums", response={201: AlbumOut}, summary="Create a shared album")
def create_album(request, payload: AlbumIn):
    from .models import AlbumMember
    a = Album.objects.create(owner=request.user, name=plain(payload.name), description=plain(payload.description),
                             public=payload.public)
    AlbumMember.objects.create(album=a, user=request.user, role="owner")
    return 201, _album_out(a, request)


@router.patch("/albums/{uuid:album_id}", response=AlbumOut, summary="Rename, describe, make public, set the cover (owner)")
def update_album(request, album_id: uuid.UUID, payload: AlbumPatch):
    from .models import AlbumPhoto
    a = _own_album(request.user, album_id)
    data = payload.dict(exclude_unset=True)
    if data.get("name") is not None:
        a.name = plain(data["name"])
    if "description" in data:
        a.description = plain(data["description"])
    if data.get("public") is not None:
        a.public = data["public"]
    if data.get("cover_photo_id"):
        if not AlbumPhoto.objects.filter(album=a, photo_id=data["cover_photo_id"]).exists():
            raise HttpError(400, "That photo isn't in this album")
        a.cover_photo_id = data["cover_photo_id"]
    a.save()
    return _album_out(a, request)


@router.delete("/albums/{uuid:album_id}", response={204: None}, summary="Delete a shared album (owner); the photos stay")
def delete_album(request, album_id: uuid.UUID):
    _own_album(request.user, album_id).delete()
    return 204, None


@router.get("/albums/{uuid:album_id}/members", summary="People an album is shared with (owner)")
def album_members(request, album_id: uuid.UUID):
    from .models import AlbumMember
    a = _own_album(request.user, album_id)
    return [{"id": m.id, "username": m.user.username, "name": m.user.get_full_name() or m.user.username,
             "role": m.role}
            for m in AlbumMember.objects.filter(album=a).exclude(role="owner").select_related("user")]


@router.post("/albums/{uuid:album_id}/members", response={201: dict}, summary="Share an album with someone (owner)")
def add_album_member(request, album_id: uuid.UUID, payload: MemberIn):
    from nilaya.notifications.service import notify
    from nilaya.users.models import User

    from .models import AlbumMember
    a = _own_album(request.user, album_id)
    target = get_object_or_404(User, username=payload.username)
    if target.id == request.user.id or AlbumMember.objects.filter(album=a, user=target).exists():
        raise HttpError(400, "They already have access")
    m = AlbumMember.objects.create(album=a, user=target, role=payload.role)
    notify(target, f"{request.user.get_full_name() or request.user.username} shared \"{a.name}\" with you",
           f"You can {'edit' if payload.role == 'editor' else 'view'} this album.", source="Photos",
           url=f"/photos/albums/{a.id}")
    return 201, {"id": m.id, "username": target.username, "role": payload.role}


@router.patch("/albums/{uuid:album_id}/members/{int:member_id}", summary="Change someone's role (owner)")
def update_album_member(request, album_id: uuid.UUID, member_id: int, payload: MemberPatch):
    from .models import AlbumMember
    a = _own_album(request.user, album_id)
    m = get_object_or_404(AlbumMember.objects.exclude(role="owner"), id=member_id, album=a)
    m.role = payload.role
    m.save(update_fields=["role"])
    return {"id": m.id, "role": payload.role}


@router.delete("/albums/{uuid:album_id}/members/{int:member_id}", response={204: None}, summary="Stop sharing with someone (owner)")
def remove_album_member(request, album_id: uuid.UUID, member_id: int):
    from .models import AlbumMember
    a = _own_album(request.user, album_id)
    get_object_or_404(AlbumMember.objects.exclude(role="owner"), id=member_id, album=a).delete()
    return 204, None


@router.get("/albums/{uuid:album_id}/photos", response=PageOut)
def album_photos(request, album_id: uuid.UUID, before: Optional[datetime.datetime] = None, limit: int = 120,
                 before_id: Optional[uuid.UUID] = None):
    album = get_object_or_404(Album.objects.filter(
        Q(owner=request.user) | Q(members__user=request.user) | Q(public=True)).distinct(),
        id=album_id)
    return _page(hidden_mode.visible(Photo.objects.filter(album_entries__album=album), request),
                 before, limit, before_id, user=request.user)


def _writable_album(user, album_id):
    from .models import AlbumMember
    return get_object_or_404(Album.objects.filter(
        Q(owner=user) | Q(id__in=AlbumMember.objects.filter(user=user).editing().values("album_id"))),
        id=album_id)


@router.post("/albums/{uuid:album_id}/photos", summary="Add photos you can see to a shared album you own or edit")
def add_to_album(request, album_id: uuid.UUID, payload: IdsIn):
    from .models import AlbumPhoto
    album = _writable_album(request.user, album_id)
    visible = set(library(request.user, request).filter(id__in=payload.ids).values_list("id", flat=True))
    existing = set(AlbumPhoto.objects.filter(album=album, photo_id__in=visible).values_list("photo_id", flat=True))
    new = [pid for pid in payload.ids if pid in visible and pid not in existing]
    AlbumPhoto.objects.bulk_create([AlbumPhoto(album=album, photo_id=pid) for pid in new])
    return {"added": [str(pid) for pid in new]}


@router.delete("/albums/{uuid:album_id}/photos", summary="Remove photos from a shared album you own or edit")
def remove_from_album(request, album_id: uuid.UUID, payload: IdsIn):
    from .models import AlbumPhoto
    album = _writable_album(request.user, album_id)
    removed, _ = AlbumPhoto.objects.filter(album=album, photo_id__in=payload.ids).delete()
    if album.cover_photo_id in payload.ids:  # back to the default cover (the newest photo)
        Album.objects.filter(id=album.id).update(cover_photo=None)
    return {"removed": removed}
