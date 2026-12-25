"""Serves the React app (frontend/, built into static_files/static/app/) for every page URL.

nilaya/urls.py sends every path outside the reserved prefixes (API, admin, files, feeds) here.
This view also:
- redirects /app/<path> (where the app used to live) and the old server-rendered pages' URLs to
  their routes (301, query string kept), so bookmarks and old notification links keep working;
- sends signed-out visitors of private routes to /login?next=<path> (public routes: sign-in,
  public calendars, countdowns, availability and public shared albums);
- answers 404 for the removed upload portal (/photos/upload), signed in or not, and for the pages of apps that are
  off (nilaya/registry.py);
- tells the app which apps, integrations and shared services are on, in a JSON block (apps_json), installed apps'
  modules included, and, signed in with one of those on, writes the import map that hands them the libraries the
  app shares (import_map);
- sets the CSRF cookie (the sign-in form posts with it) and a strict Content-Security-Policy.

admin_login replaces Django admin's own sign-in page (nilaya/urls.py).
"""

import base64
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import quote

from django.conf import settings
from django.contrib import admin
from django.http import (HttpResponse, HttpResponseForbidden, HttpResponseNotFound, HttpResponsePermanentRedirect,
                         HttpResponseRedirect)
from django.middleware.csrf import get_token
from django.utils.html import json_script

from nilaya import registry
from nilaya.utils import local_path

INDEX = Path(settings.REPO_DIR) / "frontend" / "dist" / "index.html"
IMPORT_MAP = "importmap.json"  # next to index.html: what the build shares with installed apps (frontend/vite.config.ts)

# Never served by the app (nilaya/urls.py keeps them out of the catch-all): unknown paths there 404.
# ocm and ocm-provider: Open Cloud Mesh, standard federation (the legacy discovery path and the protocol's endpoints).
# Nilaya Link, the family tier, needs nothing more: it lives under api/v3/federation/ and .well-known/nilaya.
RESERVED = ("api", "admin", "static", "media", "private", "photo_cdn", "photo_view", "photo_clip", "feeds", ".well-known",
            "dav", "ocm", "ocm-provider")

# Removed pages: a plain 404 rather than the app (or, signed out, the sign-in page).
GONE = re.compile(r"^/photos/upload/?$")

# Routes signed-out visitors may open; everything else goes to the sign-in page first.
PUBLIC = re.compile(r"^/(?:(?:login|register)/?$|calendar/(?:public|countdown|availability)/|shared/)")

# The app is fully bundled (no inline scripts, no CDNs): only same-origin code may run. The one inline script is the
# import map (data the browser reads, but CSP treats it as a script), allowed by its own hash only. Styles allow
# 'unsafe-inline' for React/Leaflet style attributes; images also come from OpenStreetMap tiles.
CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self'{hashes}",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob: https://*.tile.openstreetmap.org",
    "media-src 'self' blob:",
    "connect-src 'self'",
    "font-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'self'",
])


def csp(*hashes):
    """The Content-Security-Policy, letting the inline scripts with these sha256 hashes run too (the import map)."""
    return CSP.format(hashes="".join(f" 'sha256-{h}'" for h in hashes))

# Old server-rendered pages whose new route has a different path (same-path pages such as /tasks/
# or /calendar/public/<id>/ need nothing: the app's router ignores the trailing slash).
LEGACY = {
    "/accounts/login/": "/login",
    "/accounts/register/": "/register",
    "/accounts/logout/": "/",
    "/accounts/profile/": "/settings",
    "/accounts/change_password/": "/settings#set-password",
    "/apps/": "/",
    "/map/": "/places",
    "/settings/api-keys/": "/settings#set-api",
    "/analytics/": "/settings/usage",
    "/photos/map_new/": "/photos/map",
    "/photos/search/": "/photos/browse",
    "/photos/geoguessr_ent/": "/photos/locate",
}
LEGACY_PATTERNS = [
    (re.compile(r"^/accounts/profile/([\w.@+-]+)/$"), lambda m, q: f"/users/{m[1]}"),
    (re.compile(r"^/photos/superlatives/([\w-]+)/$"), lambda m, q: f"/photos/superlatives?cat={m[1]}"),
    (re.compile(r"^/photos/search/(cities|countries|cameras|objects)/$"), lambda m, q: f"/photos/browse?by={m[1]}"),
    (re.compile(r"^/photos/day/(\d{4})/(\d{1,2})/(\d{1,2})/$"),
     lambda m, q: f"/photos/day/{int(m[1]):04d}-{int(m[2]):02d}-{int(m[3]):02d}"),
    (re.compile(r"^/photos/view-photo/([0-9a-fA-F-]{36})/$"), lambda m, q: f"/photos?photo={m[1]}"),
    # Old notification links: a contact (/contacts/?id=<id>).
    (re.compile(r"^/contacts/$"), lambda m, q: f"/contacts?person={q['id']}" if re.fullmatch(r"[0-9a-fA-F-]{36}", q.get("id", "")) else None),
    # A shared album's old link (/photos/?album=<id>) opens its public page (members can open it too).
    (re.compile(r"^/photos/$"), lambda m, q: f"/shared/albums/{q['album']}" if re.fullmatch(r"[0-9a-fA-F-]{36}", q.get("album", "")) else None),
]


def _with_query(target, request, drop=()):
    """Append the request's query string (minus `drop`) to target, before any #fragment."""
    params = request.GET.copy()
    for key in drop:
        params.pop(key, None)
    qs = params.urlencode()
    if not qs:
        return target
    path, hash_, frag = target.partition("#")
    return path + ("&" if "?" in path else "?") + qs + hash_ + frag


def legacy_target(request):
    """The new URL for an old one, or None. Always a path on this site: /app//evil.com goes to /evil.com."""
    path = request.path
    if path == "/app" or path.startswith("/app/"):
        return local_path(_with_query(path[4:] or "/", request))
    if path in LEGACY:
        return _with_query(LEGACY[path], request)
    for pattern, build in LEGACY_PATTERNS:
        m = pattern.match(path)
        if m:
            target = build(m, request.GET)
            if target:
                return _with_query(target, request, drop=("album", "id") if "?" in target or "/shared/" in target else ())
    return None


def web_url(app_id, name):
    """Where an installed app's web file is served: its web/<name> is /static/apps/<id>/<name> (settings.py)."""
    return f"{settings.STATIC_URL}apps/{app_id}/{name.removeprefix('web/')}"


def apps_json(switches):
    """What's on, for the app (frontend/src/lib/apps.ts): each app and platform part with its name, page routes and
    menu entry (its manifest's [web]), an installed app's module and stylesheet URLs, then the integrations and shared
    services. A <script type="application/json"> block: data, never run, so the CSP needs nothing for it;
    json_script escapes it for HTML."""
    def entry(a):
        spec = registry.APPS[a]
        return {"id": a, "name": spec["name"], **({"core": True} if spec.get("core") else {}),
                "routes": spec.get("routes", []), "nav": spec.get("nav"),
                **{key: web_url(a, spec[key]) for key in ("module", "style") if key in spec}}

    data = {"apps": [entry(a) for a in switches.apps], "integrations": list(switches.integrations),
            "shared": list(switches.shared)}
    return json_script(data, "nilaya-apps")


_cache = {}


def _built(path, parse=str):
    """A file of the build, parsed, re-read only when a deploy changed it."""
    mtime = path.stat().st_mtime
    if _cache.get(path, (None,))[0] != mtime:
        _cache[path] = (mtime, parse(path.read_text()))
    return _cache[path][1]


def _script(text):
    """An import map's inline script and its CSP hash. JSON with every < escaped, so it can't end the script early."""
    text = json.dumps(json.loads(text), separators=(",", ":")).replace("<", "\\u003c")
    digest = base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()
    return f'<script type="importmap">{text}</script>', digest


def import_map(switches):
    """The import map, as (script, hash), when an installed app with a module is on, else None. Installed apps'
    modules import React, React DOM, React Router, React Query and @nilaya/sdk by bare name; the map points those
    names at the very chunks the app's own bundle uses (one React), as the build listed them in importmap.json. An
    import map must be inline, and is allowed by its hash alone (csp()). A build without the file (an old one)
    gets no map: installed apps' modules then fail to load, and the app leaves them out."""
    path = INDEX.with_name(IMPORT_MAP)
    if not any("module" in registry.APPS[a] for a in switches.apps) or not path.exists():
        return None
    return _built(path, _script)


def index(request):
    target = legacy_target(request)
    if target:
        return HttpResponsePermanentRedirect(target)
    if GONE.match(request.path):
        return HttpResponseNotFound("This page no longer exists.", content_type="text/plain")
    switches = registry.active
    if switches.off_route and switches.off_route.match(request.path):  # an app that's off: as if it never existed
        return HttpResponseNotFound("Not found.", content_type="text/plain")
    signed_in = request.user.is_authenticated
    if not signed_in and not PUBLIC.match(request.path):
        return HttpResponseRedirect("/login?next=" + quote(local_path(request.get_full_path()), safe="/"))
    if not INDEX.exists():
        return HttpResponse("The interface isn't built on this server yet: run frontend/build.sh.",
                            status=503, content_type="text/plain")
    get_token(request)  # the CSRF cookie, for the sign-in form and every later write
    # The app reads these to pick its routes before any request (no inline script runs): signed in or not, and
    # what's on (lib/apps.ts).
    # Signed in, installed apps' modules load (signed out, only the public pages exist): the import map comes first,
    # before any module script.
    imports = import_map(switches) if signed_in else None
    head = (f'<head>{imports[0] if imports else ""}<meta name="nilaya-session" content="{int(signed_in)}">'
            f'{apps_json(switches)}')
    html = _built(INDEX).replace("<head>", head, 1)
    response = HttpResponse(html, content_type="text/html")
    # index.html names the hashed bundles: never cache it, so a deploy is picked up on the next load.
    response["Cache-Control"] = "no-cache"
    response["Content-Security-Policy"] = csp(*([imports[1]] if imports else []))
    return response


def admin_login(request):
    """Django admin's sign-in page, replaced by the app's, so a password is only ever checked by the
    app's sign-in, which limits failed attempts (users/auth_api.py). The admin itself still lets in only
    active staff: anyone else signed in gets a 403 here instead of a loop back to /login."""
    target = local_path(request.GET.get("next"), "/admin/")
    if not target.startswith("/admin/"):
        target = "/admin/"
    if not request.user.is_authenticated:
        return HttpResponseRedirect("/login?next=" + quote(target, safe="/"))
    if not admin.site.has_permission(request):
        return HttpResponseForbidden("Your account can't open the admin.", content_type="text/plain")
    return HttpResponseRedirect(target)


def favicon(request):
    return HttpResponsePermanentRedirect(settings.STATIC_URL + "app/favicon.ico")
