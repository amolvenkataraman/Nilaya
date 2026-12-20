# SPDX-License-Identifier: MIT
"""/api/v3/bookmarks/: list (optionally by tag), add and delete the signed-in person's bookmarks.

Nilaya signs the request in before a view runs (a session, or an API key with bookmarks:read or bookmarks:write), so
request.user is who's asking; every query is filtered by it, so nobody reaches another person's bookmarks (404)."""

import datetime
import re
import uuid
from typing import Optional

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.shortcuts import get_object_or_404
from ninja import Field, Router, Schema
from ninja.errors import HttpError

from nilaya.sdk.text import plain

from .models import Bookmark

router = Router(tags=["bookmarks"])

TAG = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
web_address = URLValidator(schemes=["http", "https"])


class BookmarkOut(Schema):
    id: uuid.UUID
    title: str
    url: str
    note: str
    tags: list[str]
    created_at: datetime.datetime


class BookmarkIn(Schema):
    url: str = Field(..., max_length=2000)
    title: str = Field("", max_length=200)
    note: str = Field("", max_length=5000)
    tags: list[str] = Field(default_factory=list, max_length=20)


def tag_of(text):
    tag = plain(text).lower()
    if not TAG.match(tag):
        raise HttpError(400, f"{text!r} isn't a tag: lower-case letters, digits, - and _, up to 32 characters")
    return tag


@router.get("/", response=list[BookmarkOut])
def list_bookmarks(request, tag: Optional[str] = None):
    """The person's bookmarks, newest first; with `tag`, only those tagged with it."""
    rows = Bookmark.objects.filter(owner=request.user)
    if tag:
        # Tags are stored as a JSON list of words without quotes, so '"<tag>"' in its text is exactly that tag (a
        # lookup that works the same on PostgreSQL and SQLite).
        rows = rows.filter(tags__icontains=f'"{tag_of(tag)}"')
    return rows


@router.post("/", response={201: BookmarkOut})
def create_bookmark(request, payload: BookmarkIn):
    url = plain(payload.url)
    try:
        web_address(url)
    except ValidationError:
        raise HttpError(400, "url must be an http:// or https:// address") from None
    bookmark = Bookmark.objects.create(
        owner=request.user, url=url, title=plain(payload.title, 200) or url[:200], note=plain(payload.note),
        tags=list(dict.fromkeys(tag_of(t) for t in payload.tags)))
    return 201, bookmark


@router.delete("/{bookmark_id}", response={204: None})
def delete_bookmark(request, bookmark_id: uuid.UUID):
    get_object_or_404(Bookmark, id=bookmark_id, owner=request.user).delete()
    return 204, None
