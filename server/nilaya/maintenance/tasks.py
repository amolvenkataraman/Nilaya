import threading
import time

from celery import shared_task
from celery.utils.log import get_task_logger
from django.db import connection
from django.utils import timezone

from .jobs import available
from .models import HEARTBEAT, Run

log = get_task_logger(__name__)  # shows in the worker log (deploy/nilaya.sh window 2)
PROGRESS_EVERY_S = 1.0  # how often progress is saved for the page
LOG_EVERY_S = 15.0  # and written to the worker's log


def _heartbeat(run_id, stop):
    """Until `stop` is set, mark the run alive every HEARTBEAT: jobs that run a command report no progress, and a
    run whose heartbeat stops (the worker died) no longer blocks its job (Run.fail_stale)."""
    try:
        while not stop.wait(HEARTBEAT.total_seconds()):
            Run.objects.filter(id=run_id, status=Run.RUNNING).update(heartbeat_at=timezone.now())
    except Exception:
        log.warning("maintenance run %s: heartbeat failed", run_id, exc_info=True)
    finally:
        connection.close()  # this thread's own connection


@shared_task(ignore_result=True)
def run_job(run_id):
    # Claim the run: only a queued one starts, once (a redelivered task, or one given up on as stale, doesn't).
    now = timezone.now()
    if not Run.objects.filter(id=run_id, status=Run.QUEUED).update(status=Run.RUNNING, started_at=now, heartbeat_at=now):
        log.warning("maintenance run %s isn't queued any more (it already ran, or was given up on); not running it", run_id)
        return
    run = Run.objects.get(id=run_id)
    job = available()[run.job]
    log.info("maintenance %s started (run %s, options %s, by %s)", run.job, run.id, run.options, run.started_by)
    last, logged = [0.0], [time.monotonic()]

    def progress(done, total):
        run.done, run.total = done, total
        now = time.monotonic()
        if now - last[0] >= PROGRESS_EVERY_S or done == total:
            last[0] = now
            Run.objects.filter(id=run.id).update(done=done, total=total)
        if now - logged[0] >= LOG_EVERY_S:
            logged[0] = now
            log.info("maintenance %s: %s of %s", run.job, f"{done:,}", f"{total:,}")

    run.progress = progress
    stop = threading.Event()
    threading.Thread(target=_heartbeat, args=(run.id, stop), daemon=True, name=f"maintenance-{run.job}").start()
    try:
        run.summary, run.result = job.run(run, run.options)
        run.status = Run.DONE
    except Exception as exc:  # shown on the page; the traceback goes to the worker log
        log.exception("maintenance job %s failed", run.job)
        run.status, run.summary = Run.FAILED, f"{type(exc).__name__}: {exc}"[:300]
    finally:
        stop.set()
    run.finished_at = timezone.now()
    run.save()
    log.info("maintenance %s %s in %.0f s: %s", run.job, run.status, (run.finished_at - run.started_at).total_seconds(),
             run.summary)
