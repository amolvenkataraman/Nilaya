"""/api/v3/photos/trash: what was deleted and can still be restored (photos/trash.py), for the owners and editors of
the photos' libraries. Photos and screenshots share it."""

import datetime
import uuid
from typing import Literal, Optional

from django.conf import settings
from django.db.models import Count, F, Sum
from ninja import Field, Router, Schema
from ninja.errors import HttpError

from nilaya.apikeys.models import ApiKey

from . import trash
from .api_common import IdsIn, PhotoOut, with_favourite

router = Router()  # tags come from photos.api.router
BATCH = 200  # photos deleted for good per request: a few seconds' work


class TrashItemOut(PhotoOut):
    kind: Literal["photo", "screenshot"]
    trashed_at: datetime.datetime  # goes for good keep_days after it (TrashSummaryOut)


class TrashPageOut(Schema):
    items: list[TrashItemOut]
    next_offset: Optional[int]


class TrashSummaryOut(Schema):
    count: int
    size_kb: int    # originals and RAW files included
    keep_days: int  # how long a deleted photo stays ([photos] keep_trash_days)


@router.get("/trash", response=TrashPageOut, summary="Deleted photos and screenshots you can restore, last deleted first")
def list_trash(request, offset: int = 0, limit: int = 120):
    offset, limit = max(0, offset), max(1, min(limit, 300))
    rows = list(with_favourite(trash.visible(request), request.user).select_related("library")
                .order_by("-trashed_at", F("date_taken").desc(nulls_last=True), "id")[offset:offset + limit + 1])
    return {"items": rows[:limit], "next_offset": offset + limit if len(rows) > limit else None}


@router.get("/trash/summary", response=TrashSummaryOut, summary="How much is in Trash, and how long it stays there")
def trash_summary(request):
    found = trash.visible(request).aggregate(count=Count("id"), size=Sum("size_total_kb"))
    return {"count": found["count"], "size_kb": found["size"] or 0, "keep_days": settings.PHOTOS_KEEP_TRASH_DAYS}


@router.post("/trash/restore", summary="Take photos out of Trash, back into their albums, places and people")
def restore(request, payload: IdsIn):
    photos = list(trash.visible(request).filter(id__in=payload.ids))
    trash.restore(photos)
    return {"restored": len(photos)}


class PurgeIn(Schema):
    ids: Optional[list[uuid.UUID]] = Field(None, max_length=1000, description="None: everything you see in Trash")


class PurgeOut(Schema):
    deleted: int
    left: int  # of those asked for: ask again until it's 0, or nothing more was deleted


@router.post("/trash/delete", response=PurgeOut,
             summary=f"Delete photos in Trash for good, files included, up to {BATCH} per request (browser only)")
def delete_for_good(request, payload: PurgeIn):
    if isinstance(getattr(request, "auth", None), ApiKey):
        raise HttpError(403, "Deleting photos needs a signed-in browser session")
    chosen = trash.visible(request)
    if payload.ids is not None:
        chosen = chosen.filter(id__in=payload.ids)
    deleted = trash.purge(chosen, BATCH)
    return {"deleted": deleted, "left": chosen.count()}
