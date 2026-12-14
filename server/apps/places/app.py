"""Places plugs into the platform here (manifest: [server] register = "apps.places.app:register", docs/APPS.md)."""

from .service import PlacesService

INTRO = """Saved places in groups (your own groups plus public ones, which are read-only).

- Coordinates are WGS84 decimal degrees (6 decimal places stored).
- `GET /` filters: `group`, `category`, `q` (name, address, notes), and a map box
  (`south`, `west`, `north`, `east`; a box crossing the antimeridian works).
- `GET categories` lists the allowed `category` keys. `rating` is 1–5; send 0 to clear it."""


def register(ctx):
    ctx.service("places", PlacesService())
    ctx.guide(INTRO)
