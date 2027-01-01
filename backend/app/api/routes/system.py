"""Health, the job queue and the event log."""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Request
from kombu.exceptions import OperationalError
from sqlmodel import col, select

from app import plans, settings, worker
from app.core.db import session
from app.core.models import EventLog
from app.errors import NotFound, Refused, Unavailable
from app.notify import notifier
from app.research import views

router = APIRouter(tags=["system"])


@router.get("/health")
def health() -> dict[str, Any]:
    return {"ok": True}


def _worker() -> dict[str, Any]:
    """Whether both workers answer."""
    try:
        down = worker.down()
        return {"up": not down, "error": f"Not running: {' and '.join(down)}. Start both with make dev." if down else ""}
    except (OperationalError, OSError) as exc:
        return {"up": False, "error": f"Redis is not reachable: {type(exc).__name__}"}


@router.get("/system/status")
def status(request: Request) -> dict[str, Any]:
    return {
        "started_at": request.app.state.started_at, "uptime_seconds": round(time.time() - request.app.state.started_at),
        "dashboards": request.app.state.hub.clients, "worker": _worker(), "trader": plans.trader(), "jobs": worker.status(), "datasets": views.coverage(),
        "notifications": notifier.enabled(settings.load()),
    }


@router.get("/system/queue")
def queue() -> dict[str, Any]:
    return worker.queue()


@router.get("/system/events")
def events(level: str = "", limit: int = 200) -> list[dict[str, Any]]:
    with session() as s:
        q = select(EventLog)
        if level == "warning":
            q = q.where(col(EventLog.level).in_(("warning", "error")))
        return [e.model_dump() for e in s.exec(q.order_by(col(EventLog.ts).desc()).limit(min(max(limit, 1), 2000))).all()]


@router.post("/system/jobs/{job_id}/run")
def run_job(job_id: str) -> dict[str, Any]:
    """Hand a job to the worker. It runs there, after whatever is running now."""
    job = next((j for j in worker.status() if j["id"] == job_id), None)
    if job is None:
        raise NotFound(f"no job {job_id!r}")
    if job["running"]:
        raise Refused(f"already running: {job['label']}")
    if not _worker()["up"]:
        raise Unavailable("a Celery worker is not running: start both with `make dev`")
    if job_id in worker.waiting():
        raise Refused(f"already waiting in the queue: {job['label']}")
    worker.celery.send_task(job_id)
    return {"queued": job_id}
