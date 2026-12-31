"""The Celery app: every scheduled job, and the worker that runs them.

    celery -A app.worker worker --beat --concurrency 1

One worker with one process: jobs run one after another, so nothing downloads twice and the database
has one writer of market data. Every run is recorded (`JobRun`) for the System page.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from celery import Celery
from celery.schedules import crontab
from celery.signals import worker_init
from sqlmodel import col, delete, select

from app import settings
from app.brokers import account
from app.config import get_config
from app.core import logstore
from app.core.db import init_db, kv_get, kv_set, maintain, session
from app.core.events import publish
from app.core.models import EventLog, JobRun
from app.notify import notifier
from app.nse import datasets, sync
from app.nse.client import NseClient
from app.research import compute, report

RECENT_DAYS = 10  # what a nightly run looks back over: a late file, a missed night, a long weekend (further after a longer gap)
BACKFILL_DAYS = 400  # what the research reads
EVENT_DAYS = 30
RUN_DAYS = 90

celery = Celery("tradebuddy", broker=get_config().redis_url)
celery.conf.update(
    timezone="Asia/Kolkata", task_ignore_result=True, task_default_queue="tradebuddy", worker_prefetch_multiplier=1,
    # A thread, not a child process: on macOS the child took a job and never ran it.
    worker_pool="threads", worker_concurrency=1,
    broker_connection_retry_on_startup=True, worker_hijack_root_logger=False,
    # The API hands jobs over in a request: with Redis down it must hear so at once.
    broker_transport_options={"visibility_timeout": 6 * 3600, "socket_connect_timeout": 3},
)


@dataclass(frozen=True)
class Job:
    label: str
    schedule: str
    crontab: crontab | None = None  # None: only by hand


# NSE posts the day's files between about 18:00 and 20:00 and corrects some later. A run that finds
# everything already here costs a few requests; the morning one catches what the evening ones missed.
JOBS = {
    "nse.daily": Job("Download the day's NSE data and rebuild the research", "18:45, 20:45, 22:45 and 07:15 every day",
                     crontab(minute="45", hour="18,20,22", app=celery)),
    "nse.pre_open": Job("Download the pre-open auction's prices", "09:12, Monday to Friday", crontab(minute="12", hour="9", day_of_week="mon-fri", app=celery)),
    "nse.backfill": Job(f"Download the last {BACKFILL_DAYS} days", "by hand, once"),
    "research.rebuild": Job("Rebuild the research from the stored data", "after each download"),
    "broker.history": Job("Read past orders, trades and charges from FYERS", "19:30 every day, and after each login",
                          crontab(minute="30", hour="19", app=celery)),
    "maintenance": Job("Prune old events, compact the database", "03:30 every day", crontab(minute="30", hour="3", app=celery)),
}
celery.conf.beat_schedule = {name: {"task": name, "schedule": job.crontab} for name, job in JOBS.items() if job.crontab} | {
    "nse.daily.morning": {"task": "nse.daily", "schedule": crontab(minute="15", hour="7", app=celery)},
}


@worker_init.connect
def _open(**_: Any) -> None:
    logging.getLogger("httpx").setLevel(logging.WARNING)
    init_db(get_config().db_path)
    logstore.install()


@worker_init.connect
def _forget_interrupted(**_: Any) -> None:
    """A run the last worker died in never ended: say so, or it would show as running for ever."""
    with session() as s:
        for run in s.exec(select(JobRun).where(col(JobRun.ms).is_(None))).all():
            run.ms, run.error = 0, "interrupted: the worker stopped during this run"
            s.add(run)
        s.commit()


def record(job: str, func: Callable[[Callable[[str], None]], str]) -> str:
    """Run a job and keep its outcome. `func` is given a way to say how far it has got."""
    started = time.time()
    with session() as s:
        run = JobRun(job=job, started_at=started)
        s.add(run)
        s.commit()

    def update(**changes: Any) -> None:
        with session() as s:
            row = s.get(JobRun, run.id)
            if row is not None:
                for k, v in changes.items():
                    setattr(row, k, v)
                s.add(row)
                s.commit()

    try:
        result = func(lambda text: update(result=text))
    except Exception as exc:
        update(ms=round(1000 * (time.time() - started)), error=f"{type(exc).__name__}: {exc}"[:300])
        publish("JobFailed", f"{JOBS[job].label}: {exc}"[:500], "error", job=job)
        raise
    update(ms=round(1000 * (time.time() - started)), result=result[:300])
    return result


def _rebuild() -> str:
    """The research, and once per new trading day the news of it."""
    result = compute.rebuild()
    day = sync.last_trading_day()
    if day and kv_get("research:day") != day.isoformat():
        kv_set("research:day", day.isoformat())
        publish("DataReady", f"NSE data for {day:%d %b %Y} is in: {result}", day=day.isoformat())
        s = settings.load()
        if s.daily_report:
            notifier.send(s, "Daily report", report.build())
    else:
        publish("ResearchRebuilt", result)
    return result


def _download(days: int, progress: Callable[[str], None]) -> str:
    """Whatever could be read is researched, even when one file failed; the failure is still raised."""
    try:
        got = sync.sync(days, progress=progress)
    finally:
        done = _rebuild()
    return f"{got}; {done}"


@celery.task(name="nse.daily")
def daily() -> None:
    record("nse.daily", lambda progress: _download(sync.days_to_look_back(RECENT_DAYS, BACKFILL_DAYS), progress))


@celery.task(name="nse.backfill")
def backfill() -> None:
    record("nse.backfill", lambda progress: _download(BACKFILL_DAYS, progress))


@celery.task(name="nse.pre_open")
def pre_open() -> None:
    def run(_: Any) -> str:
        client = NseClient()
        try:
            status = sync.fetch(client, datasets.PRE_OPEN, sync.today())
        finally:
            client.close()
        if status != "ok":
            raise RuntimeError("could not read: pre_open")
        publish("ResearchRebuilt", "The pre-open prices are in")
        return "pre-open prices are in"
    record("nse.pre_open", run)


@celery.task(name="research.rebuild")
def rebuild() -> None:
    record("research.rebuild", lambda _: _rebuild())


@celery.task(name="broker.history")
def broker_history() -> None:
    def run(progress: Callable[[str], None]) -> str:
        result = account.sync_history(progress)
        publish("BrokerSynced", f"FYERS: {result}")
        return result
    record("broker.history", run)


@celery.task(name="maintenance")
def maintenance() -> None:
    def run(_: Any) -> str:
        now = time.time()
        with session() as s:
            events = s.exec(delete(EventLog).where(col(EventLog.ts) < now - EVENT_DAYS * 86_400, EventLog.level == "info")).rowcount
            events += s.exec(delete(EventLog).where(col(EventLog.ts) < now - logstore.KEEP_DAYS * 86_400)).rowcount
            s.exec(delete(JobRun).where(col(JobRun.started_at) < now - RUN_DAYS * 86_400))
            s.commit()
        return f"{events} events pruned; {maintain()['freed_pages']} pages given back"
    record("maintenance", run)


def next_run(name: str) -> float | None:
    """When a job is next due, as a timestamp."""
    due: list[timedelta] = [
        entry["schedule"].remaining_estimate(celery.now()) for entry in celery.conf.beat_schedule.values() if entry["task"] == name
    ]
    return time.time() + min(due).total_seconds() if due else None


def status() -> list[dict[str, Any]]:
    out = []
    with session() as s:
        for name, job in JOBS.items():
            last = s.exec(select(JobRun).where(JobRun.job == name).order_by(col(JobRun.id).desc()).limit(1)).first()
            out.append({
                "id": name, "label": job.label, "schedule": job.schedule, "next_run": next_run(name),
                "running": bool(last and last.ms is None), "last_run": last.started_at if last else None, "last_ms": last.ms if last else None,
                "last_result": last.result if last else "", "last_error": last.error if last else "",
            })
    return out
