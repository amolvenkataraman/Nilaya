# SPDX-License-Identifier: MIT
from django.apps import AppConfig


class BookmarksConfig(AppConfig):
    name = "nilaya_apps.bookmarks"
    label = "bookmarks"
    verbose_name = "Bookmarks"
    default_auto_field = "django.db.models.BigAutoField"
