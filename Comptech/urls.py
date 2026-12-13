"""Nilaya URL configuration (Django project: Comptech).

Everything a person opens in the browser is the React app (Comptech/spa.py): the catch-all at the
end serves it for every path outside the reserved prefixes below, and redirects old URLs. The
server itself only answers the V2 API, Django admin, ICS feeds and (locally) files.

Only the apps and integrations that are on are mounted (Comptech/registry.py): an app that's off has no URLs, so
they 404 like any unknown path. The list is built once, at start-up.
"""
import posixpath
import re

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.http import Http404
from django.urls import include, path, re_path
from django.utils.module_loading import import_string
from django.views.generic import RedirectView
from django.views.static import serve

from Comptech import registry, spa

admin.site.site_header = admin.site.site_title = "Nilaya admin"
admin.site.index_title = "Administration"
admin.site.site_url = "/"


def admin_site(switches):
    """The admin, without the models of apps that are off (Comptech/registry.py Switches.admin_hidden)."""
    if switches.everything:
        return admin.site
    site = admin.AdminSite(name="admin")
    for attr in ("site_header", "site_title", "index_title", "site_url"):
        setattr(site, attr, getattr(admin.site, attr))
    site._registry = {model: type(model_admin)(model, site) for model, model_admin in admin.site._registry.items()
                      if not switches.admin_hidden(model)}
    return site


def media(off_files):
    """Uploads for the dev server (DEBUG; nginx serves them in production), leaving out the files of apps that are
    off: the paths the rules of `manage.py apps nginx` refuse (Switches.off_files). The path is checked as serve()
    reads it (normalised), so a doubled slash or a ".." segment can't slip past."""
    def view(request, path, document_root):
        if off_files and off_files.match(settings.MEDIA_URL + posixpath.normpath(path).lstrip("/")):
            raise Http404
        return serve(request, path, document_root=document_root)
    return view


def build(switches):
    from Comptech.api_v2 import api as api_v2, build as build_api

    # The API built at start-up (Comptech/api_v2.py) is this server's; any other choice of switches (tests) builds its
    # own: ninja refuses a second API under the same namespace outside tests.
    api = api_v2 if switches is registry.active else build_api(switches)
    patterns = [
        path("api/v2/", api.urls),
        # Passwords are checked (with a limit on failures) and changed only in the app, never in the admin.
        path("admin/login/", spa.admin_login),
        path("admin/password_change/", RedirectView.as_view(url="/settings#set-password")),
        path("admin/", admin_site(switches).urls),
        path("favicon.ico", spa.favicon),
    ]
    if switches.feeds:  # private ICS feeds of the apps that are on (feeds/views.py refuses the other kinds)
        patterns.append(path("feeds/", include("feeds.urls")))
    files = switches.local_files if getattr(settings, "SERVE_FILES_WITH_DJANGO", False) else []  # local testing only (no nginx)
    patterns += [path(route, import_string(view)) for route, view in (*switches.urls, *files)]
    if settings.DEBUG:
        patterns += static(settings.MEDIA_URL, media(switches.off_files), document_root=settings.MEDIA_ROOT)
    # The app (and old-URL redirects) for every other path; unknown paths under a reserved prefix 404.
    patterns.append(re_path(r"^(?!(?:%s)(?:/|$)).*$" % "|".join(map(re.escape, spa.RESERVED)), spa.index, name="spa"))
    return patterns


urlpatterns = build(registry.active)
