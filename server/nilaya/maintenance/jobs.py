"""The maintenance jobs staff can run from Settings › Maintenance. Each is a function run(run, options)
that reports progress with run.progress(done, total) and returns (summary line, result dict).

Apps offer their jobs with ctx.jobs([...]) in their register (nilaya/sdk/context.py; Photos': apps/photos/
maintenance.py). Long jobs run in Celery (maintenance.tasks.run_job); one run of a job at a time. A job belongs to the
app (or integration) that registered it and is offered only while that is on (available(), nilaya/registry.py)."""

import io
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass, field

from django.core.management import call_command

from nilaya import registry
from nilaya.sdk import context

LOG_LIMIT = 20_000  # characters of command output kept on a run


@dataclass(frozen=True)
class Option:
    key: str
    label: str
    default: bool = False


@dataclass(frozen=True)
class Job:
    key: str
    title: str
    description: str
    group: str
    run: callable
    options: tuple = field(default_factory=tuple)
    app: str = ""  # the app (or integration) that registered it (ctx.jobs): offered only while that is on


def command(name, **kwargs):
    """A job that runs a management command with these options (option key: default), keeping its output."""
    def run(run_, options):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            call_command(name, stdout=out, stderr=out, **{k: options.get(k, v) for k, v in kwargs.items()})
        text = out.getvalue()
        run_.log = text[-LOG_LIMIT:]
        last = next((line for line in reversed(text.splitlines()) if line.strip()), "Finished")
        return last[:300], {}
    return run


def available():
    """The jobs of the apps that are on."""
    return {k: j for k, j in context.HOOKS.jobs.items() if registry.on(j.app)}
