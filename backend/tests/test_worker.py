from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest
from sqlmodel import select

from app import settings, worker
from app.core.db import session
from app.core.models import EventLog, Fetch, JobRun
from app.settings import Settings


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
    with session() as s:
        s.add(Fetch(dataset="prices", day=date(2026, 12, 30), status="ok", at=0))
        s.commit()
    worker._rebuild()
    worker._rebuild()
    assert sent == ["Daily report"]
    settings.save(Settings(daily_report=False))
    with session() as s:
        s.add(Fetch(dataset="prices", day=date(2026, 12, 31), status="ok", at=0))
        s.commit()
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
