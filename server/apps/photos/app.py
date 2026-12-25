"""Photos plugs into the platform here (manifest: [server] register = "apps.photos.app:register", docs/APPS.md)."""

from django.db.models.signals import post_delete, post_save

from nilaya.sdk import signals

from . import receivers
from .maintenance import JOBS
from .models import LibraryMember, Photo
from .service import PhotosService

INTRO = """Read-only access to the photo library the user can see.

- Media URLs (`thumb_url`, `url`) are signed paths on this server. Prefix them with the server origin
  (e.g. `https://app.example.com`). They need no cookie or key, so treat them as secret links.
- `timeline` pages newest first: pass the returned `next_before` as `before` to get the next page,
  until it's null. Filters: `video`, `favourites`, `country`, `city`.
- `favourite` is the user's own heart; `caption` is shared by everyone who sees the photo.
- `aspect` is width/height of the thumbnail; use it to lay out justified rows without loading images.
- `on-this-day` groups photos from today's date in earlier years. `summary` gives counts, size, date range
  and top places. `libraries` are camera folders; `albums` are shared albums."""


def register(ctx):
    ctx.jobs(JOBS)
    ctx.service("photos", PhotosService())
    ctx.on(signals.contact_deleted, receivers.contact_deleted, always=True)
    ctx.on(signals.contacts_merged, receivers.contacts_merged, always=True)
    ctx.on(post_save, receivers.photo_changed, sender=Photo)  # the cached library aggregates are stale (cache.py)
    ctx.on(post_delete, receivers.photo_changed, sender=Photo)
    ctx.on(post_save, receivers.library_given, sender=LibraryMember)  # group the faces in it into people
    ctx.guide(INTRO)
