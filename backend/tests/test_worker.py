from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlmodel import select

from app import settings, worker
from app.core.db import session
from app.core.models import EventLog, Fetch, JobRun
from app.market.calendar import IST
from app.nse import sync
from app.settings import Settings

EVERY = ("prices", "adjusted_closes", "indices", "fno", "participants")


def store(day: date, *names: str) -> None:
    with session() as s:
        s.add_all([Fetch(dataset=n, day=day, status="ok", at=0) for n in names])
        s.commit()


def test_every_scheduled_job_is_a_real_task() -> None:
    assert {e["task"] for e in worker.celery.conf.beat_schedule.values()} <= set(worker.JOBS) <= set(worker.celery.tasks)
    assert worker.next_run("nse.daily") and worker.next_run("nse.backfill") is None


def test_a_failed_run_is_recorded_and_told() -> None:
    def broken(_: object) -> str:
        raise RuntimeError("could not read: fno")
    with pytest.raises(RuntimeError):
        worker.record("nse.daily", broken)
    job = next(j for j in worker.status() if j["id"] == "nse.daily")
    assert not job["running"] and "could not read: fno" in job["last_error"]
    with session() as s:
        assert [e.type for e in s.exec(select(EventLog)).all()] == ["JobFailed"]


def test_a_run_the_last_worker_died_in_does_not_run_for_ever() -> None:
    with session() as s:
        s.add(JobRun(job="nse.backfill", started_at=1))
        s.commit()
    assert next(j for j in worker.status() if j["id"] == "nse.backfill")["running"]
    worker._forget_interrupted()
    job = next(j for j in worker.status() if j["id"] == "nse.backfill")
    assert not job["running"] and "interrupted" in job["last_error"]


class FakeRedis:
    """Celery's two keys: new messages are put in front of the list, and one is already with the worker."""

    def __enter__(self) -> FakeRedis:
        return self

    def __exit__(self, *_: object) -> None: ...

    def hvals(self, _: str) -> list[str]:
        return [json.dumps([{"headers": {"task": "research.rebuild"}}, "", "tradebuddy"])]

    def lrange(self, queue: str, *_: object) -> list[str]:
        return [json.dumps({"headers": {"task": t}}) for t in {worker.DATA: ("backtest", "plan.rebuild"), worker.QUICK: ("news",)}[queue]]


def test_the_queue_says_what_runs_what_waits_and_how_it_ended(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker.Redis, "from_url", lambda *_, **__: FakeRedis())
    with session() as s:
        s.add_all([JobRun(job="nse.daily", started_at=1, ms=5, result="done"), JobRun(job="gone", started_at=2, ms=5, error="x"),
                   JobRun(job="nse.history", started_at=3, result="560 of 1100 days")])
        s.commit()
    q = worker.queue()
    assert [(r["job"], r["result"]) for r in q["running"]] == [("nse.history", "560 of 1100 days")]
    assert [w["job"] for w in q["waiting"]] == ["research.rebuild", "news", "plan.rebuild", "backtest"]  # the next one first
    assert [(r["job"], r["label"]) for r in q["recent"]] == [("gone", "gone"), ("nse.daily", worker.JOBS["nse.daily"].label)]


def test_without_redis_the_queue_still_shows_the_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    def down(*_: object, **__: object) -> None:
        raise worker.RedisError
    monkeypatch.setattr(worker.Redis, "from_url", down)
    q = worker.queue()
    assert q["waiting"] == [] and q["error"]


def test_each_worker_forgets_only_its_own_runs() -> None:
    with session() as s:
        s.add_all([JobRun(job="nse.history", started_at=1), JobRun(job="news", started_at=1)])
        s.commit()
    worker._forget_interrupted(SimpleNamespace(hostname="quick@here"))
    with session() as s:
        assert s.exec(select(JobRun.job).where(JobRun.ms == None)).all() == ["nse.history"]  # noqa: E711


def test_jobs_that_build_on_each_other_share_the_queue_that_runs_one_at_a_time() -> None:
    def queue(job: str) -> str:
        return worker.celery.amqp.router.route({}, job)["queue"].name
    assert {queue(j) for j in ("nse.daily", "nse.backfill", "nse.history", "research.rebuild", "plan.rebuild", "report.daily", "backtest", "maintenance")} == {"tradebuddy"}
    assert {queue(j) for j in ("nse.pre_open", "plan.morning", "news", "broker.history", "report.weekly")} == {"quick"}


def test_a_job_never_runs_beside_itself() -> None:
    inside, most = [], []

    def work(_: object) -> str:
        inside.append(1)
        most.append(len(inside))
        time.sleep(0.05)
        inside.pop()
        return "ok"
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda _: worker.record("news", work), range(3)))
    assert most == [1, 1, 1]


def test_what_was_read_is_researched_even_when_one_file_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    rebuilt = []
    monkeypatch.setattr(worker, "_rebuild", lambda: rebuilt.append(1) or "ok")

    def failing(*_: object, **__: object) -> str:
        raise RuntimeError("could not read: fno")
    monkeypatch.setattr(worker.sync, "sync", failing)
    with pytest.raises(RuntimeError):
        worker._download(1, lambda _: None)
    assert rebuilt == [1]


def test_the_report_goes_out_once_per_trading_day(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[str] = []
    monkeypatch.setattr(worker.compute, "rebuild", lambda: "3 securities")
    monkeypatch.setattr(worker.report, "build", lambda: "text")
    monkeypatch.setattr(worker.notifier, "send", lambda s, subject, text: sent.append(subject))
    store(date(2026, 12, 30), "prices", "adjusted_closes")
    worker._rebuild()
    assert sent == []  # the indices are not in: half a day is no news
    store(date(2026, 12, 30), "indices")
    worker._rebuild()
    worker._rebuild()
    assert sent == ["Daily report"]
    settings.save(Settings(daily_report=False))
    store(date(2026, 12, 31), *worker.ESSENTIAL)
    worker._rebuild()
    assert sent == ["Daily report"]


def test_the_schedule_is_indian_time_in_every_thread() -> None:
    # The API works out the next run in a thread of its own, where Celery's "current app" is another one, on UTC.
    entries = worker.celery.conf.beat_schedule.values()
    with ThreadPoolExecutor(1) as pool:
        assert pool.submit(lambda: {str(e["schedule"].app.timezone) for e in entries}).result() == {"Asia/Kolkata"}


def test_jobs_run_one_at_a_time_in_the_workers_own_process() -> None:
    assert (worker.celery.conf.worker_pool, worker.celery.conf.worker_concurrency) == ("threads", 1)


def test_a_pre_open_file_that_could_not_be_read_fails_the_job(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker.sync, "fetch", lambda *_: "ok")
    worker.pre_open()
    monkeypatch.setattr(worker.sync, "fetch", lambda *_: "error")
    with pytest.raises(RuntimeError, match="pre_open"):
        worker.pre_open()
    with session() as s:
        assert [e.type for e in s.exec(select(EventLog)).all()] == ["ResearchRebuilt", "JobFailed"]


@pytest.fixture
def evening(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[str]]:
    """The evening of Friday 1 January 2027, with NSE and the outside world replaced."""
    did: dict[str, list[str]] = {"asked": [], "downloaded": [], "sent": []}
    monkeypatch.setattr(worker, "_now", lambda: datetime(2027, 1, 1, 18, 45, tzinfo=IST))
    monkeypatch.setattr(worker.sync, "sync_day", lambda _, day: did["asked"].append(day.isoformat()))
    monkeypatch.setattr(worker, "_download", lambda days, progress: did["downloaded"].append("all") or "done")
    monkeypatch.setattr(worker.notifier, "send", lambda s, subject, text: did["sent"].append(text))
    return did


def test_an_evening_try_asks_only_for_what_is_missing_and_stops_when_the_day_is_in(evening: dict[str, list[str]], monkeypatch: pytest.MonkeyPatch) -> None:
    worker.daily(retry=True)
    assert evening["asked"] == ["2027-01-01"] and not evening["downloaded"]
    assert "not published yet" in next(j for j in worker.status() if j["id"] == "nse.daily")["last_result"]
    monkeypatch.setattr(worker.sync, "sync_day", lambda _, day: store(day, *EVERY))
    worker.daily(retry=True)
    assert evening["downloaded"] == ["all"]
    worker.daily(retry=True)  # all in
    assert evening["downloaded"] == ["all"]


def test_no_evening_try_on_a_holiday(evening: dict[str, list[str]], monkeypatch: pytest.MonkeyPatch) -> None:
    for day in (2, 26):  # a Saturday, Republic Day
        monkeypatch.setattr(worker, "_now", lambda day=day: datetime(2027, 1, day, 22, 0, tzinfo=IST))
        worker.daily(retry=True)
    assert not evening["asked"] and not evening["sent"]


def test_a_day_still_missing_at_ten_is_told_once(evening: dict[str, list[str]], monkeypatch: pytest.MonkeyPatch) -> None:
    worker.daily(retry=True)
    assert not evening["sent"]
    monkeypatch.setattr(worker, "_now", lambda: datetime(2027, 1, 1, 22, 0, tzinfo=IST))
    worker.daily(retry=True)
    worker.daily()
    (text,) = evening["sent"]
    assert "Prices and delivery" in text and "No report" in text


def test_the_evening_runs_from_half_past_six_to_ten() -> None:
    evenings = [e["schedule"] for e in worker.celery.conf.beat_schedule.values() if e.get("kwargs") == {"retry": True}]
    at = datetime(2027, 1, 1, 0, 0, tzinfo=IST)
    due = [t for n in range(96) for t in [at + timedelta(minutes=15 * n)] if any(t.hour in c.hour and t.minute in c.minute for c in evenings)]
    assert (f"{due[0]:%H:%M}", f"{due[-1]:%H:%M}", len(due)) == ("18:30", "22:00", 15)


def test_a_plan_that_fails_does_not_hold_up_the_days_report(monkeypatch: pytest.MonkeyPatch) -> None:
    store(date(2026, 12, 31), *worker.ESSENTIAL)
    def broken() -> str:
        raise ValueError("x")
    monkeypatch.setattr(worker, "_plan", broken)
    monkeypatch.setattr(worker.compute, "rebuild", lambda: "measured")
    monkeypatch.setattr(worker.report, "build", lambda: "report")
    assert "no plan: ValueError" in worker._rebuild()
    assert worker.kv_get("research:day") == "2026-12-31"


def test_the_long_history_asks_only_for_prices_and_reads_the_splits_first() -> None:
    class Client:
        def __init__(self) -> None:
            self.asked: list[str] = []

        def get(self, url: str) -> bytes:
            self.asked.append(url)
            if "corporates-corporateActions" in url:
                return b"[]"
            raise sync.NotPublished(url)

    client = Client()
    assert "1100 days" in sync.history(1100, worker.ESSENTIAL, client)  # type: ignore[arg-type]
    actions = [u for u in client.asked if "corporates-corporateActions" in u]
    assert client.asked[:len(actions)] == actions and len(actions) == 9 and len(client.asked) == 9 + 1100
