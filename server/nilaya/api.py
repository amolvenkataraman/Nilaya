"""The API: typed, documented JSON API for every app, mounted at /api/v3/.

Usable from any platform:
- Browser: the login session cookie; unsafe methods need the CSRF token (X-CSRFToken).
- Scripts, phones, other servers: a personal API key, scoped per app and access level
  (Settings -> API keys), sent as `Authorization: Bearer nly_...` or `X-API-Key: nly_...`.
  No cookies or CSRF involved. Keys can't manage keys.
- JSON in and out, ISO 8601 datetimes with offsets, UUID ids, errors as {"detail": ...}.
- OpenAPI schema: /api/v3/openapi.json, interactive docs: /api/v3/docs (signed-in users).
- Rate limit: 600 requests/minute per key or user.
"""

import logging

from django.contrib.auth.decorators import login_required
from ninja import NinjaAPI
from ninja.security import django_auth
from ninja.throttling import AuthRateThrottle

from nilaya.apikeys.auth import BearerKey, HeaderKey
from nilaya import registry

log = logging.getLogger(__name__)


class PerPrincipalThrottle(AuthRateThrottle):
    """600 requests/minute per API key or signed-in user, keyed by primary key (not a display string).
    The counts live in the cache (Redis); if it's down, requests are allowed rather than failing."""

    def allow_request(self, request):
        try:
            return super().allow_request(request)
        except Exception:  # cache unreachable: fail open, the limit is a safety net
            log.warning("Rate limit skipped: cache unavailable")
            return True

    def get_ident(self, request):
        """A signed-out caller is counted by its real address (client_ip: X-Real-IP from our own proxy only).
        Ninja's default reads X-Forwarded-For, which the client writes, so changing it each time dodged the limit."""
        from nilaya.users.auth_api import client_ip
        return client_ip(request)

    def get_cache_key(self, request):
        auth = getattr(request, "auth", None)
        if auth is None:
            return super().get_cache_key(request)
        return self.cache_format % {"scope": self.scope, "ident": f"{auth.__class__.__name__}:{auth.pk}"}


class Api(NinjaAPI):
    # Modules split out of a bigger one keep the operation ids (module_function) they had, so the schema,
    # generated clients and guides don't change when code moves.
    SPLIT_FROM = {"apps.calendar.api_calendars": "apps.calendar.api", "apps.calendar.api_events": "apps.calendar.api",
                  "apps.calendar.api_insights": "apps.calendar.api", "apps.tasks.api_projects": "apps.tasks.api",
                  "apps.tasks.api_tasks": "apps.tasks.api", "apps.photos.api_albums": "apps.photos.api",
                  "apps.photos.api_insights": "apps.photos.api", "apps.photos.api_libraries": "apps.photos.api",
                  "apps.places.api_photos": "apps.places.api", "nilaya.geo.api": "apps.places.api"}

    def get_openapi_operation_id(self, operation):
        module = operation.view_func.__module__
        module = self.SPLIT_FROM.get(module, module)
        module = module.removeprefix("apps.").removeprefix("nilaya_apps.").removeprefix("nilaya.")  # nilaya_apps: installed
        return (module + "_" + operation.view_func.__name__).replace(".", "_")


def build(switches):
    """The API with the routers of the core and of the apps and integrations that are on (nilaya/registry.py).
    An app that's off has no routes at all: its paths 404, and its guide, schema and docs aren't there."""
    from nilaya.api_guides import register as register_guides

    api = Api(
        title="Nilaya API",
        description="The typed API of Nilaya, a self-hosted life management and logging platform: "
                    "calendar, tasks, habits, contacts, photos, places and notifications.",
        version="3.0",
        urls_namespace="api",
        auth=[BearerKey(), HeaderKey(), django_auth],
        throttle=[PerPrincipalThrottle("600/m")],
        docs_url="/docs",
        docs_decorator=login_required,
    )
    for prefix, router in switches.routers:
        api.add_router(prefix, router)
    # /api/v3/<app>/guide.md: Markdown guides generated from this schema (see nilaya/api_guides.py).
    register_guides(api, switches.scopes)
    return api


api = build(registry.active)
