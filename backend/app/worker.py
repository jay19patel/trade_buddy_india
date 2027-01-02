"""The Celery app: every scheduled job, and the worker that runs them.

    celery -A app.worker worker --beat -Q tradebuddy -n data@%h --concurrency 1
    celery -A app.worker worker -Q quick -n quick@%h --concurrency 3

Two workers. `data` runs one job after another, as each needs what the last one stored: nothing downloads
twice and the database has one writer of market data. `quick` runs the jobs that stand alone, three at a
time, so that a long download or backtest does not hold up the morning check. Every run is recorded
(`JobRun`) for the System page.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from datetime import time as clock
from typing import Any

from celery import Celery
from celery.schedules import crontab
from celery.signals import worker_init
from kombu.exceptions import OperationalError
from redis import Redis, RedisError
from sqlmodel import col, delete, select

from app import morning, news, plans, reports, settings, watch
from app.agents import desk, score
from app.backtest import engine, intraday
from app.brokers import account
from app.config import get_config
from app.core import logstore
from app.core.db import backup, init_db, kv_get, kv_set, maintain, session
from app.core.events import publish
from app.core.models import EventLog, JobRun, News
from app.market import calendar
from app.notify import notifier
from app.nse import datasets, sync, validate
from app.nse.client import NseClient
from app.research import compute, ideas, report

RECENT_DAYS = 10  # what a nightly run looks back over: a late file, a missed night, a long weekend (further after a longer gap)
BACKFILL_DAYS = 400  # what the research reads
HISTORY_DAYS = 1100  # what a backtest of a year-long holding needs
EVENT_DAYS = NEWS_DAYS = 30
RUN_DAYS = 90
RECENT_RUNS = 15  # finished runs the System page lists
LATE = clock(22, 0)  # a trading day's files that are not in by now are told of
# What the day's news and report stand on. The F&O and participants' files are waited for, but hold nothing up.
ESSENTIAL = ("prices", "adjusted_closes", "indices")

log = logging.getLogger(__name__)

DATA, QUICK = "tradebuddy", "quick"  # the queues, one to a worker

celery = Celery("tradebuddy", broker=get_config().redis_url)
celery.conf.update(
    timezone="Asia/Kolkata", task_ignore_result=True, task_default_queue=DATA, worker_prefetch_multiplier=1,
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
    quick: bool = False  # needs nothing of the data jobs, and may run beside them


# NSE posts the day's files between about 18:00 and 20:00 and corrects some later. From 18:30 only what is
# missing is asked for, until it is here; 22:45 and 07:15 are full runs, for the lists and what came late.
JOBS = {
    "nse.daily": Job("Download the day's NSE data and rebuild the research", "every 15 minutes from 18:30 to 22:00 until the day is in, then 22:45 and 07:15",
                     crontab(minute="45", hour="22", app=celery)),
    "nse.pre_open": Job("Download the pre-open auction's prices", "09:12, Monday to Friday", crontab(minute="12", hour="9", day_of_week="mon-fri", app=celery), quick=True),
    "nse.backfill": Job(f"Download the last {BACKFILL_DAYS} days", "by hand, once"),
    "nse.history": Job(f"Download the prices of the last {HISTORY_DAYS} days, for the backtest", "by hand, once, in the evening or at a weekend: about an hour"),
    "research.rebuild": Job("Rebuild the research from the stored data", "after each download"),
    "broker.history": Job("Read past orders, trades and charges from FYERS", "19:30 every day, and after each login",
                          crontab(minute="30", hour="19", app=celery), quick=True),
    "plan.rebuild": Job("Make the next day's ideas and drafts again", "after each new day's data; by hand after changing a limit"),
    "plan.morning": Job("Check the plan, the login, the prices and the news before the market opens", "08:45, Monday to Friday",
                        crontab(minute="45", hour="8", day_of_week="mon-fri", app=celery), quick=True),
    "plan.guard": Job("Tell when the trader is down or FYERS is not logged in", "every 5 minutes from half an hour before the market opens; only trouble is listed",
                      crontab(minute="*/5", app=celery), quick=True),
    "news": Job("Read the companies' announcements from NSE", "every hour from 07:35 to 22:35", crontab(minute="35", hour="7-22", app=celery), quick=True),
    "report.daily": Job("Make the day's report as a PDF", "after each new day's data; by hand for a fresh one"),
    "report.weekly": Job("Make this week's review as a PDF", "09:00 on Saturday; by hand for a fresh one", crontab(minute="0", hour="9", day_of_week="sat", app=celery), quick=True),
    "backtest": Job("Replay the strategies on past prices", "10:00 on Sunday; intraday ones only while logged in to FYERS", crontab(minute="0", hour="10", day_of_week="sun", app=celery)),
    **{f"agent.{name}": Job(f"AI: {a.label}", a.schedule, quick=True) for name, a in desk.AGENTS.items()},  # handed over only once the data jobs are done
    "maintenance": Job("Prune old events, compact the database and copy it", "03:30 every day", crontab(minute="30", hour="3", app=celery)),
}
celery.conf.task_routes = {name: {"queue": QUICK} for name, job in JOBS.items() if job.quick}
_turn = {name: threading.Lock() for name in JOBS}  # a job never runs beside itself
celery.conf.beat_schedule = {name: {"task": name, "schedule": job.crontab} for name, job in JOBS.items() if job.crontab} | {
    "nse.daily.morning": {"task": "nse.daily", "schedule": crontab(minute="15", hour="7", app=celery)},
} | {
    f"nse.daily.evening.{i}": {"task": "nse.daily", "schedule": when, "kwargs": {"retry": True}}
    for i, when in enumerate((
        crontab(minute="30,45", hour="18", app=celery), crontab(minute="*/15", hour="19-21", app=celery), crontab(minute="0", hour="22", app=celery),
    ))
} | {
    f"agent.{name}.scheduled": {"task": f"agent.{name}", "schedule": crontab(minute=minute, hour="9-14", day_of_week="mon-fri", app=celery), "kwargs": {"scheduled": True}}
    for name, minute in (("intraday", "*/15"), ("trade_manager", "50"))
}


@worker_init.connect
def _open(**_: Any) -> None:
    for name in ("httpx", "LiteLLM"):
        logging.getLogger(name).setLevel(logging.WARNING)
    init_db(get_config().db_path)
    logstore.install()


@worker_init.connect
def _forget_interrupted(sender: Any = None, **_: Any) -> None:
    """A run the last worker died in never ended: say so, or it would show as running for ever. Each worker
    speaks for its own jobs: the other one's may well be running."""
    quick = getattr(sender, "hostname", "").startswith(f"{QUICK}@")
    if quick:
        desk.forget_interrupted()
    with session() as s:
        for run in s.exec(select(JobRun).where(col(JobRun.ms).is_(None))).all():
            if (run.job in JOBS and JOBS[run.job].quick) != quick:
                continue
            run.ms, run.error = 0, "interrupted: the worker stopped during this run"
            s.add(run)
        s.commit()


def record(job: str, func: Callable[[Callable[[str], None]], str]) -> str:
    """Run a job and keep its outcome. `func` is given a way to say how far it has got."""
    with _turn[job]:
        return _record(job, func)


def _record(job: str, func: Callable[[Callable[[str], None]], str]) -> str:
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


def _plan() -> str:
    return f"{ideas.build()}; {plans.draft()}"


def _rebuild() -> str:
    """The research, and once per new trading day the news of it, when what it stands on is all in."""
    result = compute.rebuild()
    day = sync.last_trading_day()
    if day and kv_get("research:day") != day.isoformat() and not sync.missing(day, ESSENTIAL):
        try:
            result += f"; {_plan()}"
        except Exception as exc:  # the day's report still goes out; the System page shows this
            log.exception("plan_failed")
            result += f"; no plan: {type(exc).__name__}"
        for what, func in (("watchlist", lambda: watch.evening(day)), ("PDF", lambda: reports.daily(day)), ("AI scores", score.update)):
            try:
                func()
            except Exception as exc:
                log.exception("evening_step_failed")
                result += f"; no {what}: {type(exc).__name__}"
        kv_set("research:day", day.isoformat())
        publish("DataReady", f"NSE data for {day:%d %b %Y} is in: {result}", day=day.isoformat())
        if doubts := validate.doubts(day):
            publish("DataDoubts", f"{day:%d %b %Y}: {'; '.join(doubts)}", "warning")
        s = settings.load()
        if s.daily_report:
            notifier.send(s, "Daily report", "\n".join([report.build(), *doubts]))
        _call_agent("researcher")
    else:
        publish("ResearchRebuilt", result)
    return result


def _call_agent(name: str) -> None:
    """Hand an agent its turn. Without the queue it is missed, and nothing else is."""
    if not desk.on():
        return
    try:
        celery.send_task(f"agent.{name}", kwargs={"scheduled": True})
    except (OperationalError, OSError):
        log.exception("agent_not_called")


def _download(days: int, progress: Callable[[str], None]) -> str:
    """Whatever could be read is researched, even when one file failed; the failure is still raised."""
    try:
        got = sync.sync(days, progress=progress)
    finally:
        done = _rebuild()
    return f"{got}; {done}"


def _now() -> datetime:
    return datetime.now(calendar.IST)


def _ask_again(today: date) -> bool:
    """Ask for the files of today that are missing, and only those. Whether any came."""
    before = sync.missing(today)
    client = NseClient()
    try:
        sync.sync_day(client, today)
    finally:
        client.close()
    return sync.missing(today) != before


def _tell_if_late() -> None:
    """Once a day, when the evening's tries are over and a file is still not here."""
    now = _now()
    today = now.date()
    if now.time() < LATE or kv_get("late:day") == today.isoformat() or not calendar.has_session(today) or not (missing := sync.missing(today)):
        return
    kv_set("late:day", today.isoformat())
    text = f"Not in by {LATE:%H:%M} for {today:%d %b %Y}: {', '.join(missing)}. It is tried again at 22:45 and 07:15."
    if sync.missing(today, ESSENTIAL):
        text += " No report is made for the day until then."
    publish("DataLate", text, "error")
    notifier.send(settings.load(), "NSE data is late", text)


@celery.task(name="nse.daily")
def daily(retry: bool = False) -> None:
    """A `retry` is one of the evening's: it does nothing once the day is in, or on a holiday."""
    today = _now().date()
    if retry and (not calendar.has_session(today) or not sync.missing(today)):
        return

    def run(progress: Callable[[str], None]) -> str:
        if retry and not _ask_again(today):
            return f"not published yet: {', '.join(sync.missing(today))}"
        return _download(sync.days_to_look_back(RECENT_DAYS, BACKFILL_DAYS), progress)
    try:
        record("nse.daily", run)
    finally:
        _tell_if_late()


@celery.task(name="nse.backfill")
def backfill() -> None:
    record("nse.backfill", lambda progress: _download(BACKFILL_DAYS, progress))


@celery.task(name="nse.history")
def history() -> None:
    def run(progress: Callable[[str], None]) -> str:
        client = NseClient()
        try:
            return sync.history(HISTORY_DAYS, ESSENTIAL, client, progress)
        finally:
            client.close()
    record("nse.history", run)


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


@celery.task(name="plan.rebuild")
def rebuild_plan() -> None:
    def run(_: Any) -> str:
        result = _plan()
        publish("PlanChanged", result)
        return result
    record("plan.rebuild", run)


@celery.task(name="plan.morning")
def morning_check() -> None:
    if calendar.has_session(_now().date()):
        record("plan.morning", lambda _: morning.check())
        _call_agent("fund_manager")


@celery.task(name="plan.guard")
def guard() -> None:
    if text := morning.guard(_now()):
        record("plan.guard", lambda _: text)


@celery.task(name="news")
def read_news() -> None:
    def run(_: Any) -> str:
        result = news.update()
        publish("NewsRead", result)
        return result
    record("news", run)
    _call_agent("trade_manager")


@celery.task(name="report.daily")
def daily_report() -> None:
    def run(_: Any) -> str:
        if (day := sync.last_trading_day()) is None:
            raise RuntimeError("no market data yet: download it first")
        return reports.daily(day)
    record("report.daily", run)


@celery.task(name="report.weekly")
def weekly_report() -> None:
    record("report.weekly", lambda _: reports.weekly(_now().date()))


@celery.task(name="backtest")
def backtest() -> None:
    def run(progress: Callable[[str], None]) -> str:
        result = f"{engine.run(progress)}; {intraday.run(progress)}"
        publish("PlanChanged", result)
        return result
    record("backtest", run)
    _call_agent("scientist")


def _agent(name: str) -> None:
    @celery.task(name=f"agent.{name}")
    def task(scheduled: bool = False) -> None:
        """A `scheduled` run does nothing, and is not recorded, when there is nothing to ask about."""
        try:
            if not scheduled or desk.due(name):
                record(f"agent.{name}", lambda progress: desk.run(name, progress))
        finally:
            if scheduled and name == "researcher":
                _call_agent("fund_manager")


for _name in desk.AGENTS:
    _agent(_name)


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
            s.exec(delete(News).where(col(News.at) < now - NEWS_DAYS * 86_400))
            s.exec(delete(JobRun).where(col(JobRun.started_at) < now - RUN_DAYS * 86_400))
            s.commit()
        desk.prune(now)
        return f"{events} events pruned; {maintain()['freed_pages']} pages given back; copied to {backup()}"
    record("maintenance", run)


def next_run(name: str) -> float | None:
    """When a job is next due, as a timestamp."""
    due: list[timedelta] = [
        entry["schedule"].remaining_estimate(celery.now()) for entry in celery.conf.beat_schedule.values() if entry["task"] == name
    ]
    return time.time() + min(due).total_seconds() if due else None


def waiting() -> list[str]:
    """The jobs handed over and not begun, the next one first, from where Celery keeps them in Redis."""
    with Redis.from_url(get_config().redis_url, socket_connect_timeout=3, socket_timeout=3) as r:
        taken = [json.loads(m)[0] for m in r.hvals("unacked")]  # fetched by the worker, waiting for the running job to end
        queued = [json.loads(m) for q in (QUICK, DATA) for m in reversed(r.lrange(q, 0, -1))]  # new ones are put in front
    return [m["headers"]["task"] for m in taken + queued]


def label(name: str) -> str:
    return JOBS[name].label if name in JOBS else name  # a job since removed still has its runs


def queue() -> dict[str, Any]:
    """What is running, what waits behind it, and how the latest runs ended."""
    with session() as s:
        running = s.exec(select(JobRun).where(col(JobRun.ms).is_(None)).order_by(col(JobRun.id))).all()
        recent = s.exec(select(JobRun).where(col(JobRun.ms).is_not(None)).order_by(col(JobRun.id).desc()).limit(RECENT_RUNS)).all()
        out: dict[str, Any] = {k: [r.model_dump() | {"label": label(r.job)} for r in rows] for k, rows in (("running", running), ("recent", recent))}
    try:
        return out | {"waiting": [{"job": name, "label": label(name)} for name in waiting()], "error": ""}
    except RedisError as exc:
        return out | {"waiting": [], "error": f"The waiting jobs cannot be read: {type(exc).__name__}"}


def down() -> list[str]:
    """The workers that do not answer, asked over the queue itself."""
    up = {name.partition("@")[0] for reply in celery.control.ping(timeout=1.0) for name in reply}
    return [name for name in ("data", QUICK) if name not in up]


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
