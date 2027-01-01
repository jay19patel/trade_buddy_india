"""Costs, sizes, the market's mood, the replay of the past, and the ideas and drafts made from them."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from itertools import pairwise

import pytest

from app import plans, settings
from app.backtest import costs, engine, intraday
from app.core.db import kv_get, session
from app.core.models import BacktestTrade, EquityDay, Fetch, Idea, IndexMember, Metric, TradePlan
from app.market import calendar
from app.market.calendar import IST
from app.research import ideas, mood
from app.research.prices import Bar
from app.settings import Settings
from app.strategies.base import Context, Decision
from app.strategies.intraday_breakout import IntradayBreakout
from app.strategies.long_term_trend import LongTermTrend
from app.strategies.short_term_trend import ShortTermTrend

DAY = date(2027, 1, 1)
RISE = [100 * 1.0015**i * (1.02 if i % 2 else 1) for i in range(299)] + [100 * 1.0015**299 * 1.04]  # and a breakout


def bars(closes: list[float], volume: float = 1e6, end: date = DAY) -> list[Bar]:
    return [Bar(end - timedelta(days=len(closes) - 1 - i), c, c * 1.01, c * 0.99, c, volume, 50, 40) for i, c in enumerate(closes)]


# -- costs and sizes ------------------------------------------------------------------------------------


def test_charges_by_hand() -> None:
    # Delivery, 1,00,000 bought and 1,10,000 sold: 20 + 20 brokerage, fees on 2,10,000, 18% GST on both, STT 210, stamp 15, DP 14.75.
    fees = 210_000 * (0.0030699 + 0.0001) / 100
    assert costs.charges(100_000, 110_000, False) == pytest.approx((40 + fees) * 1.18 + 210 + 15 + 14.75)
    # Intraday, 10,000 each way: 0.03% is 3 an order, under the cap; STT on the sale only.
    assert costs.charges(10_000, 10_000, True) == pytest.approx((6 + 20_000 * 0.0031699 / 100) * 1.18 + 2.5 + 0.3)
    assert costs.round_trip(100, 110, 10, True) == pytest.approx(costs.charges(1000, 1100, True) + 2100 * 0.0005)


def test_the_quantity_is_the_lower_of_risk_and_capital() -> None:
    s = Settings()  # 1,00,000; 1% risk; 5 positions of 20,000
    assert ideas.size(s, 100, 90) == 100  # 1,000 over 10 a share
    assert ideas.size(s, 1000, 990) == 20  # 20,000 over 1,000 a share
    assert ideas.size(s, 30_000, 29_000) == 0 and ideas.size(s, 100, 100) == 0


def test_profit_loss_and_expectation() -> None:
    profit, cost = ideas.outcome(100, 110, 100, False)
    assert profit == pytest.approx(1000 - cost) and cost == costs.round_trip(100, 110, 100, False)
    record = {"enough": True, "held_out": {"win_rate": 40.0, "avg_win_r": 2.0, "avg_loss_r": 1.0}}
    assert engine.expected(record, 1000, 50) == pytest.approx(0.4 * 2000 - 0.6 * 1000 - 50)
    assert engine.expected(record | {"enough": False}, 1000, 50) is None


# -- the mood --------------------------------------------------------------------------------------------


def test_the_mood_sets_how_many_trades() -> None:
    up, down = [100 + i for i in range(200)], [300 - i for i in range(200)]
    good = mood.read(up, 70, [12], {"FII": 100, "DII": 50}, 5)
    assert (good["mood"], good["max_trades"]) == ("bullish", 5)
    bad = mood.read(down, 20, [25], {"FII": -900, "DII": 50}, 5)
    assert (bad["mood"], bad["max_trades"]) == ("bearish", 0) and "No trade" in bad["advice"]
    empty = mood.read([], None, [], {}, 5)
    assert empty["max_trades"] == 0 and all("not available" in p["text"] for p in empty["parts"])


# -- the strategies ------------------------------------------------------------------------------------------


def test_each_strategy_fires_with_its_levels_in_order() -> None:
    busy = bars([100 + i * 0.1 for i in range(80)])
    busy[-1] = Bar(DAY, 108, 111, 107.5, 110.8, 3e6, 50, 40)
    steady = bars(RISE)
    for strategy, b in ((IntradayBreakout(), busy), (ShortTermTrend(), steady), (LongTermTrend(), steady)):
        d = strategy.decide(Context("X", b))
        assert d.side == "buy", (strategy.name, d.reason)
        assert d.stop < d.low <= d.entry <= d.high < d.target < d.target2 and (d.target - d.entry) / (d.entry - d.stop) >= 1.5
        assert len(d.reasons) == 3 and d.risk and d.invalid
        assert strategy.decide(Context("X", b[:20])).side is None


# -- the past --------------------------------------------------------------------------------------------------


def test_a_day_that_touches_both_is_a_loss_and_a_gap_is_not_bought() -> None:
    d = Decision("buy", "", entry=100, low=99, high=101, stop=95, target=110)
    def run(*after: tuple[float, float, float, float], hold: int = 3) -> object:
        b = bars([100.0]) + [Bar(DAY + timedelta(days=i + 1), *x, 1, 1, None) for i, x in enumerate(after)]
        return engine.follow(b, 0, d, hold)
    assert run((100, 111, 94, 100)) == (1, 100, 95, "stop")
    assert run((100, 101, 99, 100), (93, 94, 90, 91)) == (2, 100, 93, "stop")  # opened below the stop: sold there, not at it
    assert run((100, 101, 99, 100), (112, 113, 111, 112)) == (2, 100, 112, "target")
    assert run((102, 120, 101, 115)) is None and run((98, 120, 97, 115)) is None
    assert run((100, 101, 99, 100), (100, 101, 99, 100.5), (100, 101, 99, 100.7)) == (3, 100, 100.7, "time")


def test_the_replay_never_shows_a_day_that_had_not_happened() -> None:
    seen = []

    class Spy(ShortTermTrend):
        def decide(self, ctx: Context) -> Decision:
            seen.append(ctx.bars[-1].day)
            c = ctx.bars[-1].close
            return Decision("buy", "", entry=c, low=c * 0.9, high=c * 1.1, stop=c * 0.5, target=c * 2)

    b = bars([100.0] * 120)
    trades = engine.replay(Spy(), "X", b, DAY, 10)
    assert trades[0]["day"] == seen[0] == b[engine.WARM_UP].day and trades[0]["exit_day"] > trades[0]["day"]
    assert all(x["exit_day"] <= y["day"] for x, y in pairwise(trades))  # one at a time
    assert trades[-1]["day"] <= b[-21].day  # the last ones, whose end is not known, are left out
    assert engine.replay(Spy(), "X", b, DAY, 1000) == []  # never liquid


def test_odds_come_from_the_held_out_part_and_need_thirty_trades() -> None:
    def rows(n: int, win: float) -> list[dict[str, object]]:
        return [{"strategy": "short_term_trend", "version": 1, "symbol": f"S{i}", "day": DAY - timedelta(days=i), "entry": 100.0, "stop": 95.0,
                 "exit": 110.0 if i % 10 < win * 10 else 95.0, "exit_day": DAY, "reason": "target"} for i in range(n)]
    engine.save("short_term_trend", rows(50, 0.5))
    few = engine.stats()["short_term_trend"]
    assert few["held_out"]["trades"] < 30 and not few["enough"] and not few["paused"] and few["tested"]
    engine.save("short_term_trend", rows(200, 0.5))
    good = engine.stats()["short_term_trend"]
    assert good["enough"] and good["held_out"]["trades"] == 60 and good["held_out"]["win_rate"] == 50 and good["held_out"]["avg_win_r"] == 2
    assert good["all"]["trades"] == 200 and not good["paused"]
    engine.save("short_term_trend", rows(200, 0.1))
    assert engine.stats()["short_term_trend"]["paused"]
    assert not engine.stats()["intraday_breakout"]["tested"]


def test_intraday_waits_for_a_close_above_the_level_on_volume() -> None:
    d = Decision("buy", "", entry=100, low=100, high=102, stop=97, target=106)
    start = datetime(2027, 1, 1, 9, 15, tzinfo=IST).timestamp()
    before = [[start - 86_400 + 300 * i, 99, 99.5, 98.5, 99, 1000] for i in range(30)]
    quiet = [[start + 300 * i, 99, 99.5, 98.5, 99, 1000] for i in range(5)]
    def after(*more: list[float]) -> list[list[float]]:
        return before + quiet + [[start + 300 * (5 + i), *x] for i, x in enumerate(more)]
    burst = [99.5, 101, 99, 100.8, 3000]
    assert intraday.follow(after(burst, [101, 103, 100, 102, 900], [102, 107, 101, 106, 900]), DAY, d, calendar.hours(DAY).closes) == (101, 106, "target")
    assert intraday.follow(after([99.5, 101, 99, 100.8, 1100], [101, 107, 100, 106, 900]), DAY, d, calendar.hours(DAY).closes) is None  # no volume
    assert intraday.follow(after(burst, [103, 107, 102.5, 106, 900]), DAY, d, calendar.hours(DAY).closes) is None  # past the maximum entry
    assert intraday.follow(after(burst, [101, 107, 96, 106, 900]), DAY, d, calendar.hours(DAY).closes) == (101, 97, "stop")


# -- ideas and drafts -----------------------------------------------------------------------------------------


def fill(symbols: int = 6, **over: object) -> None:
    """Stocks in an uptrend that broke out on the last day, all in the Nifty 500."""
    days = [DAY - timedelta(days=i) for i in range(299, -1, -1)]
    with session() as s:
        s.add(Fetch(dataset="prices", day=DAY, status="ok", at=0))
        for n in range(symbols):
            symbol = f"UP{n}"
            for i, day in enumerate(days):
                c = RISE[i]
                s.add(EquityDay(day=day, symbol=symbol, series="EQ", open=c * 0.995, high=c * 1.01, low=c * 0.985, close=c, prev_close=c, volume=1e6, turnover_cr=50, trades=10, deliv_pct=40))
            s.add(IndexMember(index_name="Nifty 500", symbol=symbol))
            s.add(Metric(**{"symbol": symbol, "name": symbol, "kind": "stock", "industry": "Banks" if n < 4 else "IT", "day": DAY, "close": c, "turnover_cr": 50.0, "sma50": c * 0.9} | over))
        s.commit()


def test_what_is_refused() -> None:
    m = Metric(symbol="X", name="X", kind="stock", industry="", day=DAY, close=100, turnover_cr=50)
    d = Decision("buy", "", entry=100, low=99, high=101, stop=95, target=110, target2=115)
    s = Settings()
    assert ideas.refuse(m, d, None, DAY, s) == ""
    assert "results" in ideas.refuse(m, d, DAY, DAY, s) and not ideas.refuse(m, d, DAY + timedelta(days=1), DAY, s)
    assert "1.5" in ideas.refuse(m, Decision("buy", "", entry=100, low=99, high=101, stop=95, target=107), None, DAY, s)
    assert "little" in ideas.refuse(Metric(**m.model_dump() | {"turnover_cr": 9}), d, None, DAY, s)
    assert "surveillance" in ideas.refuse(Metric(**m.model_dump() | {"surveillance": "ASM"}), d, None, DAY, s)


def test_ideas_for_the_next_trading_day_and_drafts_within_the_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(calendar, "today", lambda: DAY)
    fill()
    assert "04 Jan" in ideas.build()  # Friday's data, Monday's plan
    found = ideas.latest()
    swing = [i for i in found["ideas"] if i["horizon"] == "swing"]
    assert len(swing) == 6 and swing[0]["for_day"] == date(2027, 1, 4) and swing[0]["win_rate"] is None and swing[0]["expected"] is None
    assert swing[0]["qty"] * swing[0]["high"] <= 20_000
    monkeypatch.setattr(ideas, "market_mood", lambda *_: {"mood": "bullish", "max_trades": 5, "advice": "", "parts": [], "score": 2})
    ideas.build()
    plans.draft()
    rows = plans.upcoming()["plans"]
    assert {p["day"] for p in rows} == {date(2027, 1, 4)} and sorted(p["sector"] for p in rows) == ["Banks", "Banks", "IT", "IT"]
    plans.approve(rows[0]["id"])
    plans.draft()  # again: the approved one stays, and nothing is in twice
    again = plans.upcoming()["plans"]
    assert len(again) == 4 and sum(p["status"] == "APPROVED" for p in again) == 1
    monkeypatch.setattr(calendar, "today", lambda: date(2027, 1, 6))
    assert "too old" in plans.draft() and ideas.latest()["stale"]


def test_no_draft_from_a_weak_market_or_a_losing_strategy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(calendar, "today", lambda: DAY)
    fill(2)
    ideas.build()
    assert kv_get("ideas")["mood"]["max_trades"] == 0 and plans.draft().startswith("0 ")  # no Nifty history: no trade
    monkeypatch.setattr(ideas, "market_mood", lambda *_: {"mood": "bullish", "max_trades": 5, "advice": "", "parts": [], "score": 2})
    with session() as s:
        s.add_all(BacktestTrade(strategy=n, symbol=f"S{i}", day=DAY - timedelta(days=i), version=1, entry=100, stop=95, exit=95, exit_day=DAY, reason="stop", held_out=True)
                  for i in range(40) for n in ("short_term_trend", "intraday_breakout"))
        s.commit()
    ideas.build()
    assert plans.draft().startswith("0 ")
    with session() as s:
        from sqlmodel import select
        assert s.exec(select(Idea).where(Idea.horizon == "swing")).first().expected < 0 and s.exec(select(TradePlan)).first() is None


def test_the_limits_can_be_changed_but_never_the_mode() -> None:
    assert settings.apply_changes(settings.load(), {"capital": 200_000}).capital == 200_000
    with pytest.raises(settings.SettingsError):
        settings.apply_changes(settings.load(), {"mode": "live"})
