"""Nilaya URL configuration (Django project: Comptech).

Everything a person opens in the browser is the React app (Comptech/spa.py): the catch-all at the
end serves it for every path outside the reserved prefixes below, and redirects old URLs. The
server itself only answers the V2 API, Django admin, ICS feeds and (locally) files.
"""
import re

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.generic import RedirectView

from Comptech import spa
from Comptech.api_v2 import api as api_v2
from photos.imaging import heif_as_jpeg

admin.site.site_header = admin.site.site_title = "Nilaya admin"
admin.site.index_title = "Administration"
admin.site.site_url = "/"

urlpatterns = [
    path("api/v2/", api_v2.urls),
    # Passwords are checked (with a limit on failures) and changed only in the app, never in the admin.
    path("admin/login/", spa.admin_login),
    path("admin/password_change/", RedirectView.as_view(url="/settings#set-password")),
    path("admin/", admin.site.urls),
    path("feeds/", include("feeds.urls")),
    path("favicon.ico", spa.favicon),
    path("photo_view/<str:signature>/<path:path>", heif_as_jpeg),  # HEIF photos as JPEG (photos/imaging.py)
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

if getattr(settings, "SERVE_FILES_WITH_DJANGO", False):  # local testing only (no nginx)
    from Comptech import localfiles
    urlpatterns += [
        path("private/<str:signature>/<path:path>", localfiles.private),
        path("photo_cdn/<str:signature>/<path:path>", localfiles.photo_cdn),
    ]

# The app (and old-URL redirects) for every other path; unknown paths under a reserved prefix 404.
urlpatterns += [
    re_path(r"^(?!(?:%s)(?:/|$)).*$" % "|".join(map(re.escape, spa.RESERVED)), spa.index, name="spa"),
]
