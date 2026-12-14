# SPDX-License-Identifier: MIT
"""register(ctx): how an app plugs into the platform at run time (docs/APPS.md, "register(ctx)").

What the server needs before Django is ready (API prefixes, task modules, beat entries, scopes, routes, menu entries,
integrations) is in the app's manifest. What runs is wired here: the manifest names a register function
([server] register = "apps.calendar.app:register"), and once Django is ready (nilaya/apps.py) start() calls the
register of every app that's on, in load order, with a Context that records what the app offers:

    ctx.feed(kind, build)             its private ICS feeds: build(feed, request) returns the ICS text (nilaya/feeds
                                      keeps the tokens, routing and headers); the kind must be in its manifest's feeds
    ctx.jobs(jobs)                    maintenance jobs (nilaya.maintenance.jobs.Job), offered while the app is on
    ctx.service(name, obj)            what other apps may call: services.get(name) (nilaya/sdk/services.py). name is
                                      the app's id, or one of its integrations ("calendar.tasks")
    ctx.on(signal, receiver, sender)  a receiver (nilaya.sdk.signals, or Django's model signals for its own models)
    ctx.on(..., always=True)          one that keeps the app's own rows right when other apps' rows change (a
                                      place deleted, contacts merged): connected while the app is installed, even
                                      switched off, since its tables are still there and would point at nothing
    ctx.guide(intro)                  the intro of its API guide, /api/v3/<app>/guide.md (nilaya/api_guides.py)
    ctx.when(integration, module)     module's register(ctx) runs too, only while that integration (one of the app's
                                      own) is on: code that needs the other app lives there, and only there may
                                      it import that app (nilaya/tests/test_boundaries.py)

Each register writes into its own record, kept only when it returns: one that raises (or records something another
app already has) is logged and its app is skipped like an app with a broken manifest (registry.skip: off, the reason
in registry.SKIPPED and `manage.py app list`), with the apps and integrations that need it. What the apps that are
on offer is HOOKS, which the platform reads. An app that is off offers nothing: its register runs only so that its
always=True receivers are kept (HOOKS.kept), and everything else it records is dropped.
"""

import logging
from dataclasses import dataclass, field, replace
from importlib import import_module

from nilaya import registry

log = logging.getLogger(__name__)


@dataclass
class Hooks:
    feeds: dict = field(default_factory=dict)  # feed kind -> build(feed, request)
    jobs: dict = field(default_factory=dict)  # key -> Job, its app set to the app (or integration) it belongs to
    services: dict = field(default_factory=dict)  # app id or integration -> what it offers
    guides: dict = field(default_factory=dict)  # app id -> its API guide's intro
    receivers: list = field(default_factory=list)  # (app, signal, receiver, sender)
    always: list = field(default_factory=list)  # the receivers above registered with always=True
    kept: list = field(default_factory=list)  # always=True receivers of installed apps that are off
    when: list = field(default_factory=list)  # (app, integration, module): every one asked for, on or not

    def merge(self, other, app):
        """Take what one register recorded; ValueError (and nothing taken) when it clashes with what's here."""
        for kind in ("feeds", "jobs", "services", "guides"):
            clash = set(getattr(self, kind)) & set(getattr(other, kind))
            if clash:
                raise ValueError(f"{app} registers {kind} another app has: {', '.join(sorted(clash))}")
        for kind in ("feeds", "jobs", "services", "guides"):
            getattr(self, kind).update(getattr(other, kind))
        self.receivers += other.receivers
        self.always += other.always
        self.when += other.when


HOOKS = Hooks()  # what the apps that are on registered (start()); empty until Django is ready


class Context:
    """What one app's register(ctx) (or one of its integration modules') is given."""

    def __init__(self, app, hooks, integration=None):
        self.app, self.integration, self._hooks = app, integration, hooks
        self._spec = registry.APPS[app]
        self._integrations = {name for name, spec in registry.INTEGRATIONS.items() if spec["app"] == app}

    def feed(self, kind, build):
        if kind not in self._spec.get("feeds", ()):
            raise ValueError(f"{self.app}: feed {kind!r} isn't in its manifest's [server] feeds")
        self._hooks.feeds[kind] = build

    def jobs(self, jobs):
        for job in jobs:
            self._hooks.jobs[job.key] = replace(job, app=self.integration or self.app)

    def service(self, name, obj):
        if name != self.app and name not in self._integrations:
            raise ValueError(f"{self.app}: a service is named after the app or one of its integrations, not {name!r}")
        self._hooks.services[name] = obj

    def on(self, signal, receiver, sender=None, *, always=False):
        self._hooks.receivers.append((self.app, signal, receiver, sender))
        if always:
            if self.integration:
                raise ValueError(f"{self.app}: always=True receivers belong in the app's own register, not {self.integration}'s")
            self._hooks.always.append((self.app, signal, receiver, sender))

    def guide(self, intro):
        self._hooks.guides[self.app] = intro

    def when(self, integration, module):
        if integration not in self._integrations:
            raise ValueError(f"{self.app}: {integration!r} isn't one of its integrations (its app.toml)")
        if self.integration:
            raise ValueError(f"{self.app}: an integration module can't load another ({module})")
        self._hooks.when.append((self.app, integration, module))


class Failed(Exception):
    def __init__(self, app, reason):
        super().__init__(reason)
        self.app, self.reason = app, reason


def _register(app, target, hooks, integration=None):
    """Run one register function ("module:function") into its own record, then merge it into hooks."""
    own = Hooks()
    try:
        module, _, function = target.partition(":")
        getattr(import_module(module), function)(Context(app, own, integration))
        hooks.merge(own, app)
    except Exception as e:
        log.exception("App %s: %s failed", app, target)
        raise Failed(app, f"its register ({target}) failed: {type(e).__name__}: {e}") from e


def collect(switches):
    """(hooks, failed): what the apps on in `switches` register, and {app: why} for those whose register failed.
    A failure switches that app off and starts again, so the apps and integrations that need it register nothing."""
    failed = {}
    while True:
        on = registry.Switches(switches.off_requested | set(failed))
        hooks = Hooks()
        try:
            for app in on.apps:
                if "register" in registry.APPS[app]:
                    _register(app, registry.APPS[app]["register"], hooks)
            for app, integration, module in list(hooks.when):
                if on.on(integration):
                    _register(app, f"{module}:register", hooks, integration)
        except Failed as f:
            failed[f.app] = f.reason
            continue
        for app, spec in registry.APPS.items():  # installed but off: only the receivers that keep its rows right
            if app in on.apps or app in failed or app in registry.SKIPPED or "register" not in spec:
                continue
            own = Hooks()
            try:
                module, _, function = spec["register"].partition(":")
                getattr(import_module(module), function)(Context(app, own))
            except Exception:
                log.exception("App %s (off): its register failed; none of its receivers are connected", app)
                continue
            hooks.kept += own.always
        return hooks, failed


def start():
    """Once Django is ready (nilaya/apps.py): every app that's on registers; those that fail are skipped."""
    global HOOKS
    hooks, failed = collect(registry.active)
    if failed:
        registry.skip(failed)
    for app, signal, receiver, sender in hooks.receivers + hooks.kept:
        signal.connect(receiver, sender=sender, weak=False,
                       dispatch_uid=f"{app}:{receiver.__module__}.{receiver.__qualname__}")
    HOOKS = hooks
