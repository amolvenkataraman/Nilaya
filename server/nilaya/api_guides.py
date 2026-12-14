"""Per-app API guides in Markdown, for people and AI agents building on the V2 API.

GET /api/v3/<app>/guide.md (needs a session or an API key with <app>:read). Generated from
the live OpenAPI schema, so it never drifts from the code, plus hand-written domain notes: the platform's own
(INTRO) and each app's, which it registers with ctx.guide(intro) (nilaya/sdk/context.py).
"""

import json

from django.http import HttpResponse

from nilaya.sdk import context

INTRO = {  # the platform's parts; the apps register theirs
    "me": """The signed-in user (or the key's owner): profile fields and time zone.
Use the time zone for anything you show as local dates; the API itself always returns
ISO 8601 datetimes with offsets (UTC).""",
    "notifications": """The user's notification inbox and push delivery channels.

- **Priority:** 0 Low, 10 Normal, 15 High, 20 Urgent. Each channel delivers only at or above its `min_priority`.
- **Channel kinds:** ntfy, gotify, email, discord, webhook. `GET channel-types` lists each kind's config fields.
  Secret fields are masked in responses; when patching, send blank secrets to keep the stored value.
- While the server's online mode is off, channels may only point at LAN or loopback addresses.
- `POST send` notifies yourself, which is handy for scripts ("backup finished").
- Automatic reminders are each app's: `calendar/settings` (events, deadlines, morning agenda) and
  `tasks/settings` (tasks).""",
}

COMMON = """## Authentication

Send a personal API key with every request, in either header:

    Authorization: Bearer nly_xxxxxxxx_...
    X-API-Key: nly_xxxxxxxx_...

Create keys in **Settings → API keys**. A key has per-app scopes: `{{app}}:read` allows GET, and
`{{app}}:write` allows every method (write includes read). A missing or invalid key returns **401**;
a key without the needed scope returns **403**. Keys can't create or manage keys.
(Browser pages use the login session plus an `X-CSRFToken` header instead.)

## Conventions

- Base URL: `{base}` (prefix every path below with the server origin).
- JSON request and response bodies; send `Content-Type: application/json`.
- Datetimes are ISO 8601 with an offset, e.g. `2026-11-05T17:00:00-05:00`; responses use UTC (`Z`).
- IDs are UUIDs, except some rows that only live inside another (e.g. attendees, reminders, invites).
- Errors look like `{{"detail": "..."}}`; validation errors (422) list each field in `detail`.
- PATCH is partial: send only the fields you're changing.
- Rate limit: 600 requests per minute per key (429 when exceeded).
- Full machine-readable schema: `{base}openapi.json` (signed-in browser session).
"""


def _ref_name(ref):
    return ref.rsplit("/", 1)[-1]


def _collect(schema, components, seen):
    if isinstance(schema, dict):
        if "$ref" in schema:
            name = _ref_name(schema["$ref"])
            if name not in seen:
                seen.add(name)
                _collect(components.get(name, {}), components, seen)
        for v in schema.values():
            _collect(v, components, seen)
    elif isinstance(schema, list):
        for v in schema:
            _collect(v, components, seen)


def _type(schema):
    if not schema:
        return ""
    if "$ref" in schema:
        return _ref_name(schema["$ref"])
    if "anyOf" in schema:
        return " | ".join(_type(s) for s in schema["anyOf"])
    if schema.get("type") == "array":
        return f"{_type(schema.get('items', {}))}[]"
    t = schema.get("type", "")
    if "enum" in schema:
        t += " (" + ", ".join(map(str, schema["enum"])) + ")"
    if schema.get("format"):
        t += f" ({schema['format']})"
    return t


def render(api, app, request):
    spec = api.get_openapi_schema()
    components = spec.get("components", {}).get("schemas", {})
    prefix = f"/api/v3/{app}"
    base = request.build_absolute_uri("/api/v3/")
    intro = INTRO.get(app) or context.HOOKS.guides.get(app, "")
    out = [f"# Nilaya API: {app}", "", intro.strip(), "", COMMON.format(base=base), "## Endpoints", ""]
    used = set()
    for path, ops in spec["paths"].items():
        if not (path == prefix or path.startswith(prefix + "/")) or path.endswith("/guide.md"):
            continue
        for method, op in ops.items():
            out.append(f"### {method.upper()} {path}")
            if op.get("summary"):
                out.append(op["summary"])
            out.append("")
            params = op.get("parameters", [])
            if params:
                out.append("| Parameter | In | Type | Required |")
                out.append("|---|---|---|---|")
                for p in params:
                    out.append(f"| `{p['name']}` | {p['in']} | {_type(p.get('schema', {}))} | {'yes' if p.get('required') else 'no'} |")
                out.append("")
            body = op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema")
            if body:
                out.append(f"Body: `{_type(body)}`")
                _collect(body, components, used)
            for code, resp in op.get("responses", {}).items():
                schema = resp.get("content", {}).get("application/json", {}).get("schema")
                out.append(f"Returns **{code}**" + (f": `{_type(schema)}`" if schema else ""))
                if schema:
                    _collect(schema, components, used)
            out.append("")
    if used:
        out += ["## Schemas", "", "JSON Schema of every type used above.", ""]
        for name in sorted(used):
            out += [f"### {name}", "```json", json.dumps(components.get(name, {}), indent=1), "```", ""]
    return "\n".join(out)


def _view(api, app):
    def guide(request):
        return HttpResponse(render(api, app, request), content_type="text/markdown; charset=utf-8")
    return guide


def register(api, apps):
    for app in apps:
        guide = _view(api, app)
        api.get(f"/{app}/guide.md", summary=f"Markdown guide to the {app} API (for people and AI agents)",
                tags=["guides"], operation_id=f"guide_{app}")(guide)
