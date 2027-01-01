"""The AI agents, with a pretended model. What matters: an answer that breaks the rules is not used, an agent
never gets a real order made, and a run that did not work says so."""

from __future__ import annotations

import json
import time
from datetime import date, datetime
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from app import plans, settings, trader, worker
from app.agents import desk, fund_manager, intraday, llm, score, trade_manager
from app.agents.llm import AiError
from app.backtest import engine
from app.core.db import kv_set, session
from app.core.models import AgentDecision, AgentRun, EquityDay, Fetch, Idea, News, TradePlan
from app.errors import Refused, Unavailable
from app.main import create_app
from app.market import calendar
from app.market.calendar import IST
from app.triggers import Quote

DAY = date(2027, 1, 4)
REAL_COMPLETE = llm._complete


class Model:
    """Answers in turn with what it is given; an exception is raised."""

    def __init__(self) -> None:
        self.answers: list[Any] = []
        self.asked: list[tuple[str, str, list[dict[str, str]]]] = []

    def __call__(self, model: str, key: str, messages: list[dict[str, str]], most: int = 0) -> Any:
        self.asked.append((model, key, [dict(m) for m in messages]))
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        text = a if isinstance(a, str) else json.dumps(a)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))], usage=SimpleNamespace(prompt_tokens=100, completion_tokens=10))


@pytest.fixture(autouse=True)
def model(monkeypatch: pytest.MonkeyPatch) -> Model:
    m = Model()
    monkeypatch.setattr(llm, "_complete", m)
    monkeypatch.setattr(llm, "_price", lambda _: 0.01)
    monkeypatch.setattr(calendar, "today", lambda: DAY)
    turn_on()
    kv_set("ideas", {"day": "2027-01-01", "for_day": DAY.isoformat(), "mood": {"mood": "bullish", "max_trades": 1, "advice": ""}, "refused": {}})
    return m


def turn_on(**more: Any) -> None:
    settings.save(settings.apply_changes(settings.load(), {"ai_enabled": True, "ai_model": "one/a", "ai_key": "key-one", "ai_model_2": "two/b", "ai_key_2": "key-two"} | more))


def add(row: Any) -> Any:
    with session() as s:
        s.add(row)
        s.commit()
    return row


def idea(symbol: str = "SBIN", **kw: Any) -> Idea:
    row = {"day": date(2027, 1, 1), "for_day": DAY, "horizon": "swing", "strategy": "short_term_trend", "symbol": symbol, "name": symbol, "score": 80, "close": 100, "entry": 100, "low": 99,
           "high": 101, "stop": 95, "target": 110, "target2": 115, "qty": 10, "hold": 20, "profit": 90, "loss": -60, "costs": 5, "past_trades": 0, "reasons": ["up"]}
    return add(Idea(**row | kw))


def plan(symbol: str = "SBIN", status: str = "DRAFT", **kw: Any) -> TradePlan:
    row = {"day": DAY, "created": 0, "symbol": symbol, "ticker": f"NSE:{symbol}-EQ", "horizon": "swing", "strategy": "short_term_trend", "status": status,
           "trigger": "time", "low": 99, "high": 101, "stop": 95, "target": 110, "target2": 115, "qty": 10, "hold": 20}
    return add(TradePlan(**row | kw))


def says(action: str, symbol: str = "SBIN", **kw: Any) -> dict[str, Any]:
    return {"symbol": symbol, "action": action, "confidence": 55, "reason": "because", "risk": "a fall"} | kw


def decisions() -> list[AgentDecision]:
    with session() as s:
        return list(s.exec(select(AgentDecision).order_by(AgentDecision.id)).all())


# -- the model -----------------------------------------------------------------------------------------------


def test_the_fallback_is_asked_with_its_own_key_and_no_key_is_written_down(model: Model) -> None:
    idea()
    model.answers = [RuntimeError("bad key key-one"), {"market": "calm", "verdicts": [says("good")]}]
    assert "SBIN" in desk.run("researcher")
    assert [(m, k) for m, k, _ in model.asked] == [("one/a", "key-one"), ("two/b", "key-two")]
    with session() as s:
        run = s.exec(select(AgentRun)).one()
    assert (run.status, run.model, run.calls, run.cost) == ("done", "two/b", 1, 0.01)
    assert "key-one" not in str(run.model_dump()) and "***" in str(run.steps)


def test_the_models_ollama_has_are_listed_without_those_that_cannot_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    has = [{"name": "qwen:9b", "size": 7_639_229_431, "capabilities": ["completion"]}, {"name": "embed", "capabilities": ["embedding"]},
           {"name": "big-cloud", "capabilities": ["completion"], "remote_host": "https://ollama.com"}, {"name": "old"}]
    monkeypatch.setattr(llm.httpx, "get", lambda url, timeout: httpx.Response(200, json={"models": has}, request=httpx.Request("GET", url)))
    assert llm.local() == [{"model": "ollama_chat/qwen:9b", "gb": 7.6}, {"model": "ollama_chat/old", "gb": 0.0}]
    def down(url: str, timeout: int) -> None:
        raise httpx.ConnectError("refused")
    monkeypatch.setattr(llm.httpx, "get", down)
    with pytest.raises(Unavailable, match="is it running"):
        llm.local()


def test_a_local_model_gets_room_for_the_whole_question_and_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    import litellm
    sent: dict[str, Any] = {}
    monkeypatch.setattr(litellm, "completion", lambda **kw: sent.update(kw))
    REAL_COMPLETE("ollama_chat/qwen:9b", "key-of-another", [])
    assert sent["num_ctx"] == llm.LOCAL_CONTEXT and "key-of-another" not in str(sent)


def test_an_answer_about_a_stock_nobody_asked_for_is_sent_back_then_given_up(model: Model) -> None:
    idea()
    wrong = {"market": "", "verdicts": [says("good", "TCS")]}
    model.answers = [wrong, "no json", wrong, wrong]
    with pytest.raises(AiError, match="exactly once"):
        desk.run("researcher")
    assert "exactly once" in model.asked[1][2][-1]["content"] and not decisions()
    with session() as s:
        run = s.exec(select(AgentRun)).one()
    assert run.status == "failed" and run.calls == 4  # what was spent is counted


def test_the_days_allowance_stops_the_asking(model: Model) -> None:
    idea()
    turn_on(ai_day_calls=1)
    add(AgentRun(agent="researcher", started_at=time.time() + 86_400 * 9, steps=[], calls=1, status="done"))
    with pytest.raises(Refused, match="used up"):
        desk.run("researcher")
    assert not model.asked


def test_switched_off_nothing_is_due_and_nothing_runs(model: Model) -> None:
    idea()
    assert desk.due("researcher")
    turn_on(ai_enabled=False)
    assert not desk.due("researcher")
    with pytest.raises(Refused, match="off"):
        desk.run("researcher")


# -- what they may do ------------------------------------------------------------------------------------------


def test_the_fund_manager_only_advises_until_it_is_allowed(model: Model) -> None:
    idea()
    p = plan()
    model.answers = [{"verdicts": [says("take")]}, {"verdicts": [says("take")]}, {"verdicts": [says("skip")]}]
    desk.run("fund_manager")
    assert plans.get(p.id).status == "DRAFT" and decisions()[0].setup["stop"] == 95
    turn_on(ai_auto=True)
    desk.run("fund_manager")
    assert (plans.get(p.id).status, plans.get(p.id).approved_by) == ("APPROVED", "agent")
    desk.run("fund_manager")  # the morning: it thinks again of its own
    assert plans.get(p.id).status == "CANCELLED"


def test_it_never_cancels_what_the_owner_approved_nor_takes_more_than_the_mood_allows(model: Model) -> None:
    turn_on(ai_auto=True)
    mine, other = plan(), plan("TCS")
    plans.approve(mine.id)
    both = {"verdicts": [says("take"), says("take", "TCS")]}
    model.answers = [both, {"verdicts": [says("skip"), says("take", "TCS")]}]
    fund_manager.run(desk.Log("fund_manager", lambda _: None))
    assert "at most 1" in model.asked[1][2][-1]["content"]
    assert plans.get(mine.id).status == "APPROVED" and plans.get(mine.id).approved_by == "you"
    assert plans.get(other.id).approved_by == "agent"


def test_a_plan_an_agent_approved_is_never_copied_to_real_money() -> None:
    settings.save(settings.load().model_copy(update={"mode": "live"}))
    p = plan(status="OPEN", mode="paper", approved_by="agent", bought=10)
    trader.Trader(feed=object())._copy(p, datetime.now(IST))
    with session() as s:
        assert s.exec(select(TradePlan).where(TradePlan.paper_id == p.id)).first() is None


def test_a_stop_goes_up_only_and_only_on_its_own_trades(model: Model) -> None:
    turn_on(ai_auto=True)
    own, mine = (plan(x, "OPEN", mode="paper", entry_price=100, last=108, held=10, bought=10, approved_by=by) for x, by in (("SBIN", "agent"), ("TCS", "you")))
    model.answers = [{"verdicts": [says("raise_stop", new_stop=90), says("hold", "TCS")]}, {"verdicts": [says("raise_stop", new_stop=102), says("close", "TCS")]}]
    desk.run("trade_manager")
    assert "must be above 95" in model.asked[1][2][-1]["content"]
    assert plans.get(own.id).stop_now == 102 and not plans.get(mine.id).close_asked
    for bad in (101, 109):
        with pytest.raises(Refused):
            plans.raise_stop(own.id, bad)


def test_open_trades_are_looked_at_on_big_news_and_hourly_within_the_day() -> None:
    assert not trade_manager.due()
    p = plan(status="OPEN", opened_at=time.time() - 60)
    assert not trade_manager.due()
    add(News(id="1", symbol="SBIN", at=time.time(), subject="Fraud", weight=2))
    assert trade_manager.due()
    add(AgentRun(agent="trade_manager", started_at=time.time() + 1, steps=[], status="done"))
    assert not trade_manager.due()
    plans.put(p.id, exit_by="15:00")
    assert not trade_manager.due()  # within the hour


def test_the_intraday_agent_scans_first_and_acts_only_with_a_winning_record(model: Model, monkeypatch: pytest.MonkeyPatch) -> None:
    turn_on(ai_auto=True)
    monkeypatch.setattr(intraday, "_now", lambda: datetime(2027, 1, 4, 10, 15, tzinfo=IST))
    for x in ("SBIN", "TCS", "INFY"):
        idea(x, horizon="intraday", strategy="intraday_breakout", hold=1)
    price = {"NSE:SBIN-EQ": (100.2, 99), "NSE:TCS-EQ": (97, 97), "NSE:INFY-EQ": (100, 102)}  # at its level, too low, opened too high
    monkeypatch.setattr(intraday, "Feed", lambda: SimpleNamespace(quotes=lambda names, _: {n: (Quote(*price[n]), 1) for n in names}))
    assert [i.symbol for i, _ in intraday.candidates()] == ["SBIN"]
    model.answers = [{"verdicts": [says("wait")]}, {"verdicts": [says("take")]}]
    desk.run("intraday")
    assert desk.due("intraday")  # "wait" is asked again
    desk.run("intraday")
    with session() as s:
        assert s.exec(select(TradePlan)).all() == []  # the strategy has no record
        assert "no winning record" in str(s.exec(select(AgentRun).order_by(AgentRun.id.desc())).first().steps)
    assert not desk.due("intraday")
    monkeypatch.setattr(intraday, "blocked", lambda: "")
    with session() as s:
        for d in s.exec(select(AgentDecision)).all():
            s.delete(d)
        s.commit()
    model.answers = [{"verdicts": [says("take")]}]
    desk.run("intraday")
    with session() as s:
        p = s.exec(select(TradePlan)).one()
    assert (p.status, p.approved_by, p.exit_by) == ("APPROVED", "agent", "15:00")


def test_the_scientist_sees_no_held_out_trade(model: Model) -> None:
    days = [date(2026, 1, 1 + i % 28) for i in range(80)]
    from app.core.models import BacktestTrade
    with session() as s:
        s.add_all(BacktestTrade(strategy="short_term_trend", symbol=f"S{i}", day=d, version=1, entry=100, stop=95, exit=105 if i < 40 else 77, exit_day=d, reason="target" if i < 40 else "SECRET",
                                held_out=i >= 40) for i, d in enumerate(days))
        s.commit()
    model.answers = [{"proposals": [{"strategy": "short_term_trend", "change": "wider stop", "reason": "x", "test": "y", "confidence": 20}]}]
    assert "Nothing was changed" in desk.run("scientist")
    assert "SECRET" not in model.asked[0][2][1]["content"] and decisions()[0].action == "propose"


# -- how they did ------------------------------------------------------------------------------------------------


def test_every_judged_trade_is_scored_taken_or_not(monkeypatch: pytest.MonkeyPatch) -> None:
    days = [date(2027, 1, 1), date(2027, 1, 4), date(2027, 1, 5)]
    with session() as s:
        for d, high, low in ((days[0], 101, 99), (days[1], 103, 99.5), (days[2], 111, 100)):
            s.add(Fetch(dataset="prices", day=d, status="ok", at=0))
            for x in ("SBIN", "TCS"):
                f = 10 if x == "TCS" else 1  # opens far above its zone
                s.add(EquityDay(symbol=x, day=d, series="EQ", open=100 * (f if d != days[0] else 1), high=high * f, low=low, close=100, prev_close=100, volume=1000, turnover_cr=50))
        s.commit()
    x = {"day": "2027-01-01", "close": 100, "entry": 100, "low": 99, "high": 101, "stop": 95, "target": 110, "hold": 20, "intraday": False}
    for symbol, action, setup in (("SBIN", "skip", x), ("TCS", "take", x), ("SBIN", "good", x | {"target": 130})):
        add(AgentDecision(agent="fund_manager", day=DAY, symbol=symbol, action=action, confidence=50, reason="", setup=setup))
    assert score.update() == "2 decisions scored"
    won, missed, running = decisions()
    assert won.outcome == "won" and 9 < won.result_pct < 10 and missed.outcome == "not entered" and running.outcome == ""
    fm = next(r for r in score.record() if r["agent"] == "fund_manager")
    assert fm["all"]["trades"] == 1 and fm["all"]["average_pct"] is None and engine.ENOUGH == 30  # too few to claim anything


# -- the queue and the page --------------------------------------------------------------------------------------


def test_a_quiet_scheduled_run_is_not_recorded_and_the_next_agent_is_called(model: Model, monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[str] = []
    monkeypatch.setattr(worker.celery, "send_task", lambda name, kwargs: sent.append(name))
    worker.celery.tasks["agent.trade_manager"](scheduled=True)
    with session() as s:
        assert s.exec(select(AgentRun)).all() == []
    idea()
    model.answers = [RuntimeError("down"), RuntimeError("down")]
    with pytest.raises(AiError):
        worker.celery.tasks["agent.researcher"](scheduled=True)
    assert sent == ["agent.fund_manager"]  # it goes on without the opinions


def test_the_page_says_who_runs_and_who_waits_and_gives_no_key_away(model: Model, monkeypatch: pytest.MonkeyPatch) -> None:
    idea()
    model.answers = [{"market": "calm", "verdicts": [says("good")]}]
    desk.run("researcher")
    monkeypatch.setattr(worker, "queue", lambda: {"running": [{"job": "agent.intraday"}], "waiting": [{"job": "news"}, {"job": "agent.fund_manager"}], "recent": [], "error": ""})
    with TestClient(create_app()) as c:
        assert c.get("/api/agents").status_code == 401
        c.post("/api/auth/login", json={"pin": "242425"})
        r = c.get("/api/agents")
        by = {a["id"]: a for a in r.json()["agents"]}
        assert (by["intraday"]["state"], by["fund_manager"]["state"], by["fund_manager"]["place"], by["researcher"]["state"]) == ("running", "queued", 2, "idle")
        one = c.get(f"/api/agents/runs/{r.json()['runs'][0]['id']}")
        assert one.json()["steps"] and one.json()["answer"]["market"] == "calm" and "SBIN" in one.json()["sent"]
        assert "key-one" not in r.text + one.text + c.get("/api/settings").text
        assert c.post("/api/agents/nobody/run").status_code == 422
