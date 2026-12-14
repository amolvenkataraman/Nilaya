"""/api/v3/maintenance/: staff-only maintenance jobs (Settings › Maintenance) and the state of the services
they depend on. Browser session only."""

import datetime
import logging
import uuid
from typing import Literal, Optional

from django.db import IntegrityError, transaction
from django.db.models.functions import Length
from django.shortcuts import get_object_or_404
from django.utils import timezone
from ninja import Router, Schema
from ninja.errors import HttpError
from ninja.security import django_auth

from nilaya import registry

from .jobs import available
from .models import Run

router = Router(tags=["maintenance"], auth=django_auth)
log = logging.getLogger(__name__)


def _staff(request):
    if not request.user.is_staff:
        raise HttpError(403, "Staff only")


class RunListOut(Schema):
    """A run in the job list, which the page polls while a job runs: without its output (has_log says there is
    some; /runs/{id} has it)."""
    id: uuid.UUID
    job: str
    options: dict
    status: Literal["queued", "running", "done", "failed"]
    done: int
    total: Optional[int]
    summary: str
    result: dict
    has_log: bool
    started_by: Optional[str]
    created_at: datetime.datetime
    started_at: Optional[datetime.datetime]
    finished_at: Optional[datetime.datetime]

    @staticmethod
    def resolve_started_by(obj):
        return obj.started_by.username if obj.started_by else None

    @staticmethod
    def resolve_has_log(obj):
        return bool(obj.has_log if hasattr(obj, "has_log") else obj.log)


class RunOut(RunListOut):
    log: str


class RunIn(Schema):
    options: dict = {}


def _placewise():
    from nilaya.geo import service

    try:
        return {"ok": True, **service.health()}
    except service.Unavailable as exc:
        return {"ok": False, "error": str(exc)}


@router.get("/jobs", summary="Maintenance jobs with each one's latest runs, and service status (staff)")
def jobs(request):
    _staff(request)
    Run.fail_stale(timezone.now())  # so the page shows a dead run as failed, not running forever
    runs, offered = {}, available()
    for run in (Run.objects.select_related("started_by").filter(job__in=offered).defer("log")
                .annotate(has_log=Length("log"))[:200]):
        runs.setdefault(run.job, []).append(run)
    return {
        "services": {"placewise": _placewise()} if registry.on("placewise") else {},
        "jobs": [{"key": j.key, "title": j.title, "description": j.description, "group": j.group,
                  "options": [{"key": o.key, "label": o.label, "default": o.default} for o in j.options],
                  "runs": [RunListOut.from_orm(r).dict() for r in runs.get(j.key, [])[:5]]}
                 for j in offered.values()],
    }


@router.post("/jobs/{key}/run", response={202: RunOut}, summary="Start a maintenance job (staff)")
def start(request, key: str, payload: RunIn):
    _staff(request)
    job = available().get(key)
    if job is None:
        raise HttpError(404, "No such job")
    from .tasks import run_job

    Run.fail_stale(timezone.now(), job=key)
    options = {o.key: bool(payload.options.get(o.key, o.default)) for o in job.options}
    try:
        with transaction.atomic():  # the one-active-run constraint decides between two people pressing Run
            run = Run.objects.create(job=key, options=options, started_by=request.user)
    except IntegrityError:
        raise HttpError(409, f"{job.title} is already running") from None
    try:
        run_job.delay(str(run.id))
    except Exception as exc:  # Redis (the Celery broker) is down: say so, and don't leave a queued run blocking the job
        log.warning("couldn't queue maintenance job %s", key, exc_info=True)
        Run.objects.filter(id=run.id, status=Run.QUEUED).update(
            status=Run.FAILED, finished_at=timezone.now(),
            summary=f"Couldn't queue the job (is Redis running?): {type(exc).__name__}: {exc}"[:300])
        raise HttpError(503, f"Couldn't queue {job.title}: the task queue (Redis) isn't answering. Nothing ran; "
                             "try again once it's back.") from None
    run.refresh_from_db()
    return 202, run


@router.get("/runs/{uuid:run_id}", response=RunOut, summary="One run's progress and outcome (staff)")
def get_run(request, run_id: uuid.UUID):
    _staff(request)
    return get_object_or_404(Run.objects.select_related("started_by"), id=run_id)
