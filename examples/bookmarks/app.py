# SPDX-License-Identifier: MIT
"""Bookmarks plugs into Nilaya here (app.toml: [server] register = "nilaya_apps.bookmarks.app:register")."""

INTRO = """Links worth keeping, each with a title, a note and tags. Every bookmark is its owner's alone: the API lists,
adds and deletes only the signed-in person's (or the API key owner's).

- **Adding** (`POST /api/v3/bookmarks/`): `url` is required and must be an `http://` or `https://` address. `title`
  defaults to the address. Text is stored exactly as typed (control characters dropped, trimmed).
- **Tags** are lower-case words of letters, digits, `-` and `_` (up to 32 characters, 20 per bookmark). Capitals are
  folded to lower case; a repeated tag is kept once. `GET /api/v3/bookmarks/?tag=reading` lists those tagged so.
- **Listing** returns the newest first.

Phone shortcut: `POST /api/v3/bookmarks/` with an API key (`bookmarks:write`) and `{"url": "https://..."}` saves the
page you're on."""


def register(ctx):
    ctx.guide(INTRO)
