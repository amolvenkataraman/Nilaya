# SPDX-License-Identifier: MIT
"""What apps offer each other (docs/APPS.md, "Services").

An app registers what other apps may call with ctx.service("photos", PhotosService()) in its register(ctx)
(nilaya/sdk/context.py); another app gets it with services.get("photos"). That returns None while the app is off,
skipped or not installed (or the integration, for a service named after one: "calendar.tasks"), so every caller
handles None: that is how any app can be switched off without breaking the others.
"""

from nilaya import registry
from nilaya.sdk import context


def get(name):
    """The service an app or integration registered, or None while it's off, skipped or not installed."""
    if name not in registry.KNOWN or not registry.on(name):
        return None
    return context.HOOKS.services.get(name)
