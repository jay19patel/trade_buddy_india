"""Plans, triggers, limits and orders. The clock, the prices and FYERS are all pretended."""

from __future__ import annotations

import json
import sys
import time
from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta
from datetime import time as clock
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from app import plans, risk, settings, trader
from app.brokers import account, paper
from app.brokers.base import Order, State
from app.brokers.fyers import NotConnected, RateLimited
from app.brokers.fyers_orders import FyersOrders, on_tick, tick
from app.config import DEFAULT_AUTH_PIN, get_config
from app.core import security
from app.core.db import kv_set, session
from app.core.models import CorporateAction, EquityDay, PlanEvent, PlanOrder, TradePlan
from app.errors import BrokerError, BrokerTimeout, Refused
from app.market import calendar
from app.market.calendar import IST
from app.triggers import Quote

DAY = date(2027, 1, 4)


def at(hhmm: str, day: date = DAY) -> datetime:
    return datetime.combine(day, clock.fromisoformat(hhmm), IST)


class Feed:
    def __init__(self, price: float = 100, opened: float = 100) -> None:
        self.price, self.opened, self.volume, self.rows = price, opened, 0.0, []
        self.fails: Exception | None = None

    def quotes(self, symbols: list[str], now: datetime) -> dict[str, tuple[Quote, float]]:
        if self.fails:
            raise self.fails
        self.volume += 1
        return {s: (Quote(self.price, self.opened, 99), self.volume) for s in symbols}

    def candles(self, symbol: str, now: datetime) -> list[list[float]]:
        return self.rows


@pytest.fixture(autouse=True)
def quiet(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    told: list[str] = []
    monkeypatch.setattr(trader, "tell", lambda subject, text, level="info": told.append(f"{subject}: {text}"))
    for module in (calendar, risk):
        monkeypatch.setattr(module, "today", lambda: DAY)
    yield told


def plan(status: str = "APPROVED", **kw: Any) -> TradePlan:
    row = {"day": DAY, "created": 0, "symbol": "SBIN", "ticker": "NSE:SBIN-EQ", "sector": "Banks", "horizon": "swing", "strategy": "short_term_trend", "status": status,
           "trigger": "time", "low": 99, "high": 101, "stop": 95, "target": 110, "target2": 115, "qty": 100, "hold": 20}
    with session() as s:
        p = TradePlan(**row | kw)
        s.add(p)
        s.commit()
    return p


def now_is(p: TradePlan) -> TradePlan:
    return plans.get(p.id)


def copy_of(p: TradePlan) -> TradePlan:
    """The real trade beside a paper one."""
    with session() as s:
        return s.exec(select(TradePlan).where(TradePlan.paper_id == p.id)).one()


def orders(p: TradePlan, leg: str = "") -> list[PlanOrder]:
    return [r for r in trader.Trader._rows(p) if not leg or r.leg == leg]


# -- the plan ------------------------------------------------------------------------------------------------


def test_the_next_trading_day_over_a_weekend_and_over_holidays() -> None:
    assert calendar.next_trading_day(date(2027, 1, 1)) == date(2027, 1, 4)
    assert calendar.next_trading_day(date(2027, 4, 13)) == date(2027, 4, 16)


def test_a_change_of_status_happens_once_and_is_written_down() -> None:
    p = plan("DRAFT")
    assert plans.move(p.id, "APPROVED", "yes") and not plans.move(p.id, "APPROVED", "again") and not plans.move(p.id, "OPEN", "jump")
    with session() as s:
        assert [(e.status, e.reason) for e in s.exec(select(PlanEvent)).all()] == [("APPROVED", "yes")]


def test_an_edit_keeps_the_limits_and_takes_the_approval_back() -> None:
    p = plan("APPROVED", qty=100)
    for bad in ({"qty": 170}, {"target": 104}, {"stop": 100}, {"trigger": "price"}, {"at": "08:00"}, {"trigger": "price", "level": 100, "since": "12:00", "until": "11:00"}):
        with pytest.raises(Refused):
            plans.edit(p.id, bad)
    plans.edit(p.id, {"qty": 50, "trigger": "price", "level": 100})
    assert (now_is(p).status, now_is(p).qty) == ("DRAFT", 50)
    plans.approve(p.id)
    plans.reject(p.id)
    with pytest.raises(Refused):
        plans.approve(p.id)


# -- triggers ------------------------------------------------------------------------------------------------


def test_ten_o_clock_deals_once_however_often_it_restarts() -> None:
    p, feed = plan(), Feed()
    trader.Trader(feed).tick(at("09:59:58"))
    assert now_is(p).status == "ARMED"
    for second in range(0, 20, 3):  # a new process each time
        trader.Trader(feed).tick(at(f"10:00:{second:02d}"))
    done = now_is(p)
    assert done.status == "OPEN" and done.held == 100 and len(orders(p, "entry")) == 1 and len(orders(p, "stop")) == 1
    assert done.entry_price == pytest.approx(100.05)


@pytest.mark.parametrize("stopped_at", ["TRIGGERED", "ORDER_PLACED", "sending"])
def test_a_restart_in_the_middle_goes_on_without_a_second_order(stopped_at: str) -> None:
    p = plan("TRIGGERED" if stopped_at == "TRIGGERED" else "ORDER_PLACED", mode="paper", triggered_at=at("10:00").timestamp())
    if stopped_at == "sending":
        with session() as s:
            s.add(PlanOrder(key=f"TB{p.id}E", plan_id=p.id, leg="entry", mode="paper", side="buy", qty=100, limit=101, at=at("10:00").timestamp(), status="sending"))
            s.commit()
    for second in (3, 6, 9):
        trader.Trader(Feed()).tick(at(f"10:00:0{second}"))
    assert now_is(p).status == ("SKIPPED" if stopped_at == "ORDER_PLACED" else "OPEN")
    assert len(orders(p, "entry")) == (0 if stopped_at == "ORDER_PLACED" else 1)


@pytest.mark.parametrize(("feed", "when", "status", "why"), [
    (Feed(103, 103), "09:16", "SKIPPED", "gap up"), (Feed(94, 94), "09:16", "SKIPPED", "gap down"), (Feed(94), "09:30", "SKIPPED", "below the stop"),
    (Feed(102), "10:00", "SKIPPED", "outside"), (Feed(), "10:06", "SKIPPED", "missed"), (Feed(102), "09:59", "ARMED", "watching"),
])
def test_when_it_is_not_bought(feed: Feed, when: str, status: str, why: str) -> None:
    p = plan()
    trader.Trader(feed).tick(at(when))
    assert now_is(p).status == status and why in now_is(p).reason and not orders(p)


def test_a_combined_trigger_needs_all_of_it(monkeypatch: pytest.MonkeyPatch) -> None:
    p, feed = plan(trigger="combined", level=100, low=100, exit_by="15:00", hold=1), Feed(100.5)
    t = trader.Trader(feed)
    def candle(close: float, volume: float) -> None:
        feed.rows = [[at("09:30").timestamp() - 300 * (20 - i), 99, 100, 98, 99, 1000] for i in range(20)] + [[at("09:55").timestamp(), 99, 101, 98, close, volume]]
    t.tick(at("10:00"))
    candle(99.5, 5000)
    t.tick(at("10:01"))
    candle(100.5, 1400)
    t.tick(at("10:02"))
    assert now_is(p).status == "ARMED"
    candle(100.5, 1600)
    monkeypatch.setattr(trader, "index_future", lambda now: "")  # no price for it
    monkeypatch.setattr(feed, "quotes", lambda names, now: {n: (Quote(100.5, 100, 99), now.timestamp()) for n in names if n})
    t.tick(at("10:03"))
    assert now_is(p).status == "ARMED"
    monkeypatch.setattr(trader, "index_future", lambda now: "FUT")
    t.tick(at("10:04"))
    assert now_is(p).status == "OPEN"


def test_an_untriggered_plan_expires_and_an_old_one_too() -> None:
    p, old = plan(trigger="price", level=100.5), plan(day=date(2027, 1, 1), symbol="OLD", ticker="NSE:OLD-EQ")
    t = trader.Trader(Feed())
    t.tick(at("10:00"))
    t.tick(at("14:31"))
    assert now_is(p).status == "EXPIRED" and now_is(old).status == "EXPIRED"


def test_the_index_future_rolls_after_the_last_tuesday() -> None:
    assert trader.index_future(at("10:00", date(2027, 1, 26))) == "NSE:NIFTY27JANFUT"
    assert trader.index_future(at("10:00", date(2027, 1, 27))) == "NSE:NIFTY27FEBFUT"
    assert trader.index_future(at("10:00", date(2026, 12, 30))) == "NSE:NIFTY27JANFUT"


# -- limits ----------------------------------------------------------------------------------------------------


def test_after_the_days_loss_limit_nothing_is_bought() -> None:
    plan("CLOSED", symbol="LOST", mode="paper", pnl=-2000, closed_at=at("09:40").timestamp())
    p = plan()
    trader.Trader(Feed()).tick(at("10:00"))
    assert now_is(p).status == "SKIPPED" and "loss limit" in now_is(p).reason and not orders(p)


def test_a_loss_not_yet_taken_counts_and_a_bounce_does_not_reopen_the_day() -> None:
    held = plan("OPEN", symbol="DOWN", ticker="NSE:DOWN-EQ", mode="paper", entry_price=100, held=100, bought=100, last=79, stop_now=70)
    assert risk.limit_hit(risk.state("paper"))
    plans.put(held.id, last=100)
    assert "loss limit" in risk.refuse(plan(sector="IT"), "paper")
    assert "loss limit" not in risk.refuse(plan(sector="IT"), "semi")  # the other modes' days are their own


def test_positions_sectors_capital_and_the_switch() -> None:
    new = plan(symbol="NEW", high=100, qty=100)
    for n in range(2):
        plan("OPEN", symbol=f"B{n}", mode="paper", held=10, entry_price=100, last=100)
    assert "in Banks" in risk.refuse(new, "paper")
    for n in range(3):
        plan("OPEN", symbol=f"C{n}", sector=f"s{n}", mode="paper", held=10, entry_price=100, last=100)
    assert "5 positions" in risk.refuse(new, "paper")
    risk.stop(False)
    assert "stopped" in risk.refuse(new, "paper")
    risk.resume()


def test_stop_everything_sells_what_is_open(quiet: list[str]) -> None:
    p, other = plan(), plan(symbol="LATER", ticker="NSE:LATER-EQ", at="11:00", sector="IT")
    t = trader.Trader(Feed())
    t.tick(at("10:00"))
    risk.stop(close_all=True)
    t.tick(at("10:01"))
    t.tick(at("11:00"))
    assert now_is(p).status == "CLOSED" and now_is(p).held == 0 and now_is(other).status == "SKIPPED"


def test_old_or_missing_prices_buy_nothing_and_say_so_once(quiet: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    p, feed = plan(), Feed()
    t = trader.Trader(feed)
    feed.fails = NotConnected("log in first")
    for s in range(0, 9, 3):
        t.tick(at(f"10:00:0{s}"))
    assert now_is(p).status == "ARMED" and len(quiet) == 1 and "no live prices" in quiet[0]
    frozen = {"NSE:SBIN-EQ": (Quote(99, 100), 5.0)}
    feed.fails = None
    p2 = plan(symbol="B", trigger="price", level=100)
    monkeypatch.setattr(feed, "quotes", lambda *_: frozen)
    t = trader.Trader(feed)
    t.tick(at("10:10"))
    t.tick(at("10:13"))
    assert "old" in t._trouble and t._quotes == {} and now_is(p2).status == "ARMED"


# -- a position ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("price", "when", "why"), [(94, "10:30", "stop"), (110.5, "10:30", "target"), (102, "15:00", "time")])
def test_how_it_ends(price: float, when: str, why: str) -> None:
    p, feed = plan(exit_by="15:00", hold=1), Feed()
    t = trader.Trader(feed)
    t.tick(at("10:00"))
    feed.price = price
    t.tick(at(when))
    done = now_is(p)
    assert done.status == "CLOSED" and done.reason.startswith(why) and done.held == 0
    assert done.pnl == pytest.approx((done.exit_price - done.entry_price) * 100 - done.charges) and done.charges > 0
    assert sum(r.filled for r in orders(p) if r.side == "sell") == 100


def test_trailing_moves_the_stop_to_the_entry_then_goes_for_the_second_target() -> None:
    p, feed = plan(trail=True), Feed()
    t = trader.Trader(feed)
    t.tick(at("10:00"))
    feed.price = 111
    t.tick(at("10:30"))
    assert now_is(p).status == "OPEN" and now_is(p).stop_now == now_is(p).entry_price and [r.status for r in orders(p, "stop")] == ["cancelled", "open"]
    feed.price = 99
    t.tick(at("10:31"))
    assert now_is(p).status == "CLOSED" and now_is(p).reason.startswith("stop")


def test_a_swing_position_gets_a_new_stop_each_morning() -> None:
    p, feed = plan(), Feed()
    trader.Trader(feed).tick(at("10:00"))
    trader.Trader(feed).tick(at("09:15", DAY + timedelta(days=1)))
    assert [r.status for r in orders(p, "stop")] == ["cancelled", "open"] and now_is(p).status == "OPEN"


# -- paper never reaches the broker ------------------------------------------------------------------------------


def test_paper_cannot_call_the_order_api(monkeypatch: pytest.MonkeyPatch) -> None:
    def never(*_: Any, **__: Any) -> None:
        raise AssertionError("an order reached the broker")
    for name in ("place", "cancel", "look"):
        monkeypatch.setattr(FyersOrders, name, never)
    monkeypatch.setattr(account, "client", never)
    sys.modules.pop("app.brokers.fyers_orders")
    p, feed = plan(), Feed()
    t = trader.Trader(feed)
    t.tick(at("10:00"))
    feed.price = 111
    t.tick(at("10:30"))
    assert now_is(p).status == "CLOSED" and "app.brokers.fyers_orders" not in sys.modules
    assert isinstance(trader.broker("paper", lambda _: 1.0), paper.Paper)
    with pytest.raises(ValueError, match="no broker"):
        trader.broker("", lambda _: 1.0)


# -- real orders, against a pretended FYERS ------------------------------------------------------------------------


@pytest.fixture
def real(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LIVE_TRADING", "true")
    get_config.cache_clear()
    monkeypatch.setattr(security, "using_default_pin", lambda: False)
    monkeypatch.setattr(risk.notifier, "tested", lambda s: True)
    monkeypatch.setattr(risk, "unproven", lambda p, mode: "")


class Fake:
    """A broker that answers what the test says."""

    def __init__(self) -> None:
        self.sent: list[Order] = []
        self.book: dict[str, State] = {}
        self.next = lambda o: State("filled", o.qty, o.limit) if o.stop is None else State("open")
        self.answers = True
        self.by_hand: list[dict[str, Any]] = []  # today's orders, not from this app
        self.earlier: list[dict[str, Any]] = []

    def sell_by_hand(self, qty: int, price: float, when: datetime, **kw: Any) -> dict[str, Any]:
        return {"id": "9", "exchange_id": "X9", "at": when.timestamp(), "symbol": "NSE:SBIN-EQ", "side": "sell", "filled": qty, "price": price, "product": "CNC", "tag": ""} | kw

    def orders(self, since: date | None = None, until: date | None = None) -> list[dict[str, Any]]:
        return self.earlier if since else self.by_hand

    def place(self, o: Order) -> State:
        self.sent.append(o)
        self.book[o.key] = self.next(o)
        if not self.answers:
            raise BrokerTimeout("no answer")
        return self.book[o.key]

    def look(self, o: Order, broker_id: str) -> State | None:
        return self.book.get(o.key)

    def past(self, o: Order, broker_id: str, day: date) -> State | None:
        return self.book.get(o.key)

    def cancel(self, o: Order, broker_id: str) -> State:
        have = self.book[o.key]
        if have.status == "open":
            self.book[o.key] = State("cancelled", have.filled, have.price)
        return self.book[o.key]


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch, real: None) -> Fake:
    f = Fake()
    monkeypatch.setattr(trader, "broker", lambda mode, price: paper.Paper(price) if mode == "paper" else f)
    settings.save(settings.load().model_copy(update={"mode": "live"}))
    monkeypatch.setattr(risk, "paper_days", lambda: 30)
    monkeypatch.setattr(risk, "paper_profit", lambda: 1.0)
    return f


def test_an_order_with_no_answer_is_looked_up_and_never_sent_again(fake: Fake) -> None:
    p, fake.answers = plan(), False
    trader.Trader(Feed()).tick(at("10:00"))
    fake.answers = True
    trader.Trader(Feed()).tick(at("10:00:03"))
    assert copy_of(p).status == "OPEN" and [o.side for o in fake.sent] == ["buy", "sell"]


def test_one_the_broker_never_had_fails_and_one_it_cannot_tell_of_waits(fake: Fake, monkeypatch: pytest.MonkeyPatch, quiet: list[str]) -> None:
    def silent(*_: Any) -> None:
        raise BrokerTimeout("no answer")
    monkeypatch.setattr(fake, "look", silent)
    p, fake.answers = plan(), False
    t = trader.Trader(Feed())
    t.tick(at("10:00"))
    t.tick(at("10:01"))
    assert copy_of(p).status == "ORDER_PLACED" and "never sent twice" in quiet[-1]
    monkeypatch.setattr(fake, "look", lambda *_: None)
    t.tick(at("10:02"))
    assert copy_of(p).status == "FAILED" and now_is(p).status == "OPEN" and len(fake.sent) == 1


def test_a_part_filled_is_kept_with_a_stop_for_that_part(fake: Fake) -> None:
    fake.next = lambda o: State("open", 40, 100.0) if o.side == "buy" else State("open")
    p, t = plan(), trader.Trader(Feed())
    t.tick(at("10:00"))
    assert copy_of(p).status == "ORDER_PLACED"
    t.tick(at("10:00:40"))
    assert (copy_of(p).status, copy_of(p).held, now_is(p).held) == ("OPEN", 40, 100) and fake.sent[-1].stop == 95 and fake.sent[-1].qty == 40


def test_a_rejected_entry_fails_and_a_rejected_stop_is_told_and_still_watched(fake: Fake, quiet: list[str]) -> None:
    fake.next = lambda o: State("rejected", message="no margin")
    p, t = plan(), trader.Trader(Feed())
    t.tick(at("10:00"))
    assert copy_of(p).status == "FAILED" and "no margin" in copy_of(p).reason
    fake.next = lambda o: State("rejected", message="no stop") if o.stop else State("filled", o.qty, o.limit)
    p, feed = plan(symbol="B", ticker="NSE:B-EQ"), Feed()
    t = trader.Trader(feed)
    for s in range(0, 18, 3):
        t.tick(at(f"10:00:{s:02d}"))
    assert len(orders(copy_of(p), "stop")) == trader.TRIES and "NO STOP" in " ".join(quiet)
    feed.price = 94
    t.tick(at("10:01"))
    assert copy_of(p).status == "CLOSED"


def test_the_stop_is_cancelled_before_the_sale_and_one_that_filled_first_is_the_sale(fake: Fake) -> None:
    p, feed = plan(), Feed()
    t = trader.Trader(feed)
    t.tick(at("10:00"))
    feed.price = 111
    real = copy_of(p)
    fake.book[f"TB{real.id}S1"] = State("open")
    fake_cancel = fake.cancel
    def filled_first(o: Order, broker_id: str) -> State:
        fake.book[o.key] = State("filled", o.qty, 95.0)
        return fake.book[o.key]
    fake.cancel = filled_first  # type: ignore[method-assign]
    t.tick(at("10:30"))
    t.tick(at("10:30:03"))
    assert copy_of(p).status == "CLOSED" and not orders(real, "exit")
    fake.cancel = fake_cancel  # type: ignore[method-assign]


def test_yesterdays_stop_may_have_filled_while_nothing_looked(fake: Fake, quiet: list[str]) -> None:
    p, feed = plan(), Feed()
    trader.Trader(feed).tick(at("10:00"))
    key = f"TB{copy_of(p).id}S1"
    with session() as s:
        row = s.get(PlanOrder, key)
        row.broker_id = "77"
        s.add(row)
        s.commit()
    del fake.book[key]
    trader.Trader(feed).tick(at("09:20", DAY + timedelta(days=1)))
    assert copy_of(p).status == "OPEN" and len(orders(copy_of(p), "stop")) == 1 and "not known" in quiet[-1]
    fake.book[key] = State("filled", 100, 94.9)
    trader.Trader(feed).tick(at("09:21", DAY + timedelta(days=1)))
    assert copy_of(p).status == "CLOSED" and copy_of(p).exit_price == pytest.approx(94.9)


def test_semi_waits_for_the_tap_and_gives_up_after_five_minutes(fake: Fake, quiet: list[str]) -> None:
    settings.save(settings.load().model_copy(update={"mode": "semi"}))
    p, late = plan(), plan(symbol="B", ticker="NSE:B-EQ")
    t = trader.Trader(Feed())
    t.tick(at("10:00"))
    t.tick(at("10:01"))
    assert copy_of(p).status == "TRIGGERED" and not fake.sent and any("confirm" in x for x in quiet)
    plans.confirm(copy_of(p).id)
    t.tick(at("10:02"))
    assert copy_of(p).status == "OPEN"
    t.tick(at("10:06"))
    assert copy_of(late).status == "SKIPPED" and "not confirmed" in copy_of(late).reason and now_is(late).status == "OPEN"


# -- a paper trade and the real one beside it ------------------------------------------------------------------------


def test_live_trades_on_paper_and_beside_it_with_the_same_shares(fake: Fake) -> None:
    p, feed = plan(), Feed()
    t = trader.Trader(feed)
    t.tick(at("10:00"))
    real = copy_of(p)
    assert (now_is(p).mode, now_is(p).status, real.mode, real.status, real.held) == ("paper", "OPEN", "live", "OPEN", 100)
    assert [x["id"] for x in plans.upcoming()["plans"]] == [p.id]  # the plan page shows the plan once
    feed.price = 111
    t.tick(at("10:30"))
    t.tick(at("10:30:03"))
    assert (now_is(p).status, copy_of(p).status) == ("CLOSED", "CLOSED")
    assert sum(o.qty for o in fake.sent if o.side == "sell" and o.stop is None) == 100
    both = plans.results()
    assert (both["paper"]["trades"], both["real"]["trades"]) == (1, 1)


def test_a_paper_trade_not_entered_or_a_restart_makes_no_second_real_one(fake: Fake) -> None:
    missed, p = plan(symbol="B", ticker="NSE:B-EQ", high=99.5, low=98), plan()
    for s in range(0, 9, 3):
        trader.Trader(Feed()).tick(at(f"10:00:0{s}"))
    copy_of(p)  # exactly one
    assert now_is(missed).status == "SKIPPED" and [o.side for o in fake.sent] == ["buy", "sell"]


def test_sold_on_paper_by_the_owner_is_sold_in_fyers_too_and_not_the_other_way(fake: Fake) -> None:
    p, q = plan(), plan(symbol="B", ticker="NSE:B-EQ")
    t = trader.Trader(Feed())
    t.tick(at("10:00"))
    plans.ask_close(p.id)
    plans.ask_close(copy_of(q).id)
    t.tick(at("10:01"))
    t.tick(at("10:01:03"))
    assert (now_is(p).status, copy_of(p).status, copy_of(q).status, now_is(q).status) == ("CLOSED", "CLOSED", "CLOSED", "OPEN")
    assert "with its paper trade (you asked)" in copy_of(p).reason


def test_sold_on_the_phone_ends_the_real_trade_only_and_is_never_sold_again(fake: Fake) -> None:
    p, feed = plan(), Feed()
    t = trader.Trader(feed)
    t.tick(at("10:00"))
    fake.by_hand = [fake.sell_by_hand(30, 104, at("10:05"))]
    t.tick(at("10:05:03"))
    assert copy_of(p).held == 70 and fake.sent[-1].qty == 70 and fake.sent[-1].stop == 95
    fake.by_hand = [fake.sell_by_hand(100, 104, at("10:05"))]
    t.tick(at("10:05:06"))
    real = copy_of(p)
    assert (real.status, real.exit_price, now_is(p).status, now_is(p).held) == ("CLOSED", 104, "OPEN", 100)
    assert "closed in FYERS" in real.reason and all(s.status != "open" for s in fake.book.values())
    feed.price, before = 111, len(fake.sent)
    t.tick(at("10:30"))
    t.tick(at("10:30:03"))
    assert now_is(p).status == "CLOSED" and len(fake.sent) == before
    assert {x["id"] for x in plans.live()["plans"]} == {p.id, real.id}


def test_which_sales_are_not_this_position(fake: Fake) -> None:
    p, t = plan(), trader.Trader(Feed())
    t.tick(at("10:00"))
    key = f"TB{copy_of(p).id}S1"
    fake.by_hand = [
        fake.sell_by_hand(100, 104, at("09:30")), fake.sell_by_hand(100, 104, at("10:05"), side="buy"), fake.sell_by_hand(100, 104, at("10:05"), tag=key),
        fake.sell_by_hand(100, 104, at("10:05"), symbol="NSE:SBIN27JANFUT"), fake.sell_by_hand(100, 104, at("10:05"), product="INTRADAY"),
        fake.sell_by_hand(0, 0, at("10:05")), fake.sell_by_hand(100, 104, at("10:05"), symbol="NSE:B-EQ"),
    ]
    t.tick(at("10:06"))
    assert (copy_of(p).status, copy_of(p).held) == ("OPEN", 100)


def test_sold_on_the_phone_while_the_app_was_off_is_found_the_next_day_once(fake: Fake) -> None:
    p, feed, tomorrow = plan(), Feed(), DAY + timedelta(days=1)
    fake.next = lambda o: State("filled", o.qty, o.limit, o.key) if o.stop is None else State("open", broker_id=o.key)
    trader.Trader(feed).tick(at("10:00"))
    fake.by_hand = [fake.sell_by_hand(40, 104, at("10:05"))]
    trader.Trader(feed).tick(at("10:06"))
    assert copy_of(p).held == 60
    fake.book = {k: State("cancelled") if s.status == "open" else s for k, s in fake.book.items()}  # an order lasts a day
    fake.by_hand, fake.earlier = [], [fake.sell_by_hand(40, 104, at("10:05"), id="renumbered")]
    trader.Trader(feed).tick(at("09:20", tomorrow))
    assert (copy_of(p).status, copy_of(p).held, fake.sent[-1].qty) == ("OPEN", 60, 60) and len(orders(copy_of(p), "outside")) == 1
    fake.earlier.append(fake.sell_by_hand(60, 103, at("14:00"), id="10", exchange_id="X10"))
    trader.Trader(feed).tick(at("09:21", tomorrow))
    assert (copy_of(p).status, now_is(p).status) == ("CLOSED", "OPEN")


def test_the_order_book_as_fyers_writes_it() -> None:
    row = {"id": "1", "exchOrdId": "X1", "orderDateTime": "04-Jan-2027 10:00:00", "symbol": "NSE:SBIN-EQ", "side": -1, "qty": 10, "filledQty": 10, "status": 2, "type": 2,
           "productType": "CNC", "tradedPrice": 800, "orderTag": "1:Untagged"}
    with fyers_client(lambda r: httpx.Response(200, json={"s": "ok", "orderBook": [row]})) as api:
        (o,) = api.orders()
    assert (o["side"], o["filled"], o["tag"], o["exchange_id"]) == ("sell", 10, "", "X1")


def test_real_orders_need_the_flag_a_pin_the_words_and_thirty_days(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(Refused, match="LIVE_TRADING"):
        risk.set_mode("semi", "REAL ORDERS")
    monkeypatch.setenv("LIVE_TRADING", "true")
    get_config.cache_clear()
    with pytest.raises(Refused, match="PIN"):
        risk.set_mode("semi", "REAL ORDERS")
    monkeypatch.setattr(security, "using_default_pin", lambda: False)
    with pytest.raises(Refused, match="no alert would reach you"):
        risk.set_mode("semi", "REAL ORDERS")
    monkeypatch.setattr(risk.notifier, "tested", lambda s: True)
    with pytest.raises(Refused, match="type"):
        risk.set_mode("semi", "yes")
    with pytest.raises(Refused, match="30 trading days"):
        risk.set_mode("live", "LIVE AUTO")
    lost = plan("CLOSED", mode="paper", pnl=-100)
    for n in range(30):
        plan("CLOSED", day=DAY - timedelta(days=n), mode="paper", pnl=1)
    with pytest.raises(Refused, match="made money"):
        risk.set_mode("live", "LIVE AUTO")
    plans.put(lost.id, pnl=0)
    risk.set_mode("live", "LIVE AUTO")
    assert settings.load().mode == "live"
    monkeypatch.setenv("LIVE_TRADING", "false")
    get_config.cache_clear()
    assert "LIVE_TRADING" in risk.refuse(plan(), "live")


def test_only_a_strategy_that_earned_gets_real_money_but_one_share_may_test_the_way(fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()
    record = {"label": "Trend", "enough": True, "paused": True}
    monkeypatch.setattr(risk.engine, "stats", lambda: {"short_term_trend": record})
    assert "has not earned" in risk.unproven(plan(), "live") and "has not earned" in risk.unproven(plan(qty=1), "live")
    assert risk.unproven(plan(), "paper") == "" and risk.unproven(plan(qty=1), "semi") == "" and "has not earned" in risk.unproven(plan(qty=2), "semi")
    record["paused"] = False
    assert risk.unproven(plan(), "live") == ""
    record["enough"] = False
    assert "has not earned" in risk.unproven(plan(), "live") and "has not earned" in risk.unproven(plan(strategy="gone"), "live")


def test_a_rejected_sale_is_never_given_up(fake: Fake, quiet: list[str]) -> None:
    p, feed = plan(), Feed()
    t = trader.Trader(feed)
    t.tick(at("10:00"))
    fake.next = lambda o: State("rejected", message="outside the circuit") if o.stop is None else State("open")
    feed.price = 111
    for s in range(0, 30, 3):
        t.tick(at(f"10:30:{s:02d}"))
    real = copy_of(p)
    tries = [o for o in fake.sent if o.key.startswith(f"TB{real.id}X")]
    assert (real.status, real.held, len(tries)) == ("OPEN", 100, trader.TRIES) and "outside the circuit" in quiet[-1]
    assert tries[0].limit < 111 and all(on_tick(o.limit) >= 111 for o in tries[1:])
    assert orders(real, "stop")[-1].status == "open"  # protected while it waits
    fake.next = lambda o: State("filled", o.qty, o.limit)
    t.tick(at("10:31:30"))
    t.tick(at("10:31:33"))
    assert (copy_of(p).status, copy_of(p).held) == ("CLOSED", 0) and sum(s.filled for s in fake.book.values() if s.status == "filled") == 200  # bought once, sold once


def test_a_sale_turned_away_for_too_many_requests_is_sent_again(fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    p, feed = plan(), Feed()
    t = trader.Trader(feed)
    t.tick(at("10:00"))
    place = fake.place
    def busy(o: Order) -> State:
        raise RateLimited("too many")
    monkeypatch.setattr(fake, "place", busy)
    feed.price = 94
    t.tick(at("10:30"))
    assert (copy_of(p).status, orders(copy_of(p), "exit")[-1].status) == ("OPEN", "cancelled")
    monkeypatch.setattr(fake, "place", place)
    t.tick(at("10:30:03"))
    assert copy_of(p).status == "CLOSED"


def test_a_new_stop_is_only_for_what_is_left(fake: Fake) -> None:
    p, feed = plan(trail=True), Feed()
    t = trader.Trader(feed)
    t.tick(at("10:00"))
    key = f"TB{copy_of(p).id}S1"
    fake.book[key] = State("open", 40, 95.0)
    t.tick(at("10:30"))
    assert copy_of(p).held == 60 and len(orders(copy_of(p), "stop")) == 1  # its other 60 still wait there: left alone
    cancel = fake.cancel
    def more(o: Order, broker_id: str) -> State:
        if o.key == key:
            fake.book[key] = State("open", 70, 95.0)
        return cancel(o, broker_id)
    fake.cancel = more  # type: ignore[method-assign]
    feed.price = 111  # the stop goes up to the entry
    t.tick(at("10:31"))
    t.tick(at("10:31:03"))
    assert copy_of(p).held == 30 and fake.sent[-1].qty == 30 and fake.sent[-1].stop == copy_of(p).stop_now


def test_the_stop_is_kept_at_fyers_even_when_a_price_is_missing(fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    p, feed = plan(), Feed()
    trader.Trader(feed).tick(at("10:00"))
    fake.book = {k: State("cancelled") if s.status == "open" else s for k, s in fake.book.items()}
    monkeypatch.setattr(trader.Trader, "_refresh", lambda self, p, r, now: self._keep(r, fake.book[r.key]) if r.key in fake.book else r)
    monkeypatch.setattr(feed, "quotes", lambda names, now: {"NSE:OTHER-EQ": (Quote(1, 1), 1.0)})
    trader.Trader(feed).tick(at("09:15", DAY + timedelta(days=1)))
    assert fake.sent[-1].stop == 95 and len(orders(copy_of(p), "stop")) == 2


def test_one_plan_that_breaks_does_not_keep_the_others_from_being_sold(fake: Fake, monkeypatch: pytest.MonkeyPatch, quiet: list[str]) -> None:
    p, q, feed = plan(), plan(symbol="B", ticker="NSE:B-EQ"), Feed()
    t = trader.Trader(feed)
    t.tick(at("10:00"))
    look = fake.look
    def broken(o: Order, broker_id: str) -> State | None:
        if o.symbol == "NSE:SBIN-EQ":
            raise KeyError("modified")
        return look(o, broker_id)
    monkeypatch.setattr(fake, "look", broken)
    feed.price = 94
    t.tick(at("10:30"))
    t.tick(at("10:30:03"))
    assert (copy_of(p).status, copy_of(q).status) == ("OPEN", "CLOSED") and any("SBIN: KeyError" in x for x in quiet)


def test_an_unreadable_order_of_another_stock_hides_nothing_and_one_of_this_is_an_error(fake: Fake, quiet: list[str]) -> None:
    good = {"id": "1", "orderDateTime": "04-Jan-2027 10:00:00", "symbol": "NSE:SBIN-EQ", "side": -1, "qty": 10, "filledQty": 10, "status": 2, "type": 2, "productType": "CNC", "tradedPrice": 800}
    with fyers_client(lambda r: httpx.Response(200, json={"s": "ok", "orderBook": [good | {"symbol": "MCX:GOLD-X", "status": 99}, good]})) as api:
        bad, fine = api.orders()
    assert "status" in bad["error"] and fine["filled"] == 10
    p, t = plan(), trader.Trader(Feed())
    t.tick(at("10:00"))
    fake.by_hand = [bad, fake.sell_by_hand(30, 104, at("10:05"))]
    t.tick(at("10:05:03"))
    assert copy_of(p).held == 70
    for symbol, matters in (("NSE:SBINX-EQ", False), ("NSE:SBI-EQ", False), ("NSE:NIFTY27JANFUT", False), ("BSE:SBIN-A", True), ("", True)):
        fake.by_hand, t._told = [{"symbol": symbol, "error": "odd"}], {}
        quiet.clear()
        t.tick(at("10:05:06"))
        assert any("cannot be read" in x for x in quiet) == matters, symbol


def test_an_unknown_end_of_an_old_order_is_a_broker_error() -> None:
    row = {"id_fyers": "7", "trade_date_time": "04-Jan-2027 10:00:00", "symbol": "NSE:SBIN-EQ", "transaction_type": "SELL", "qty": 1, "tradedqty": 0, "status": "Modified", "product_type": "CNC"}
    with fyers_client(lambda r: httpx.Response(200, json={"s": "ok", "data": [row]})) as api, pytest.raises(BrokerError, match="order status"):
        api.past(Order("TB1S1", "NSE:SBIN-EQ", "sell", 1, 0, False, 95), "7", DAY)


@pytest.mark.parametrize("status", ["TRIGGERED", "ORDER_PLACED"])
def test_stop_everything_also_sells_what_was_being_bought(status: str) -> None:
    p = plan(status, mode="paper", triggered_at=at("10:00").timestamp())
    if status == "ORDER_PLACED":
        with session() as s:
            s.add(PlanOrder(key=f"TB{p.id}E", plan_id=p.id, leg="entry", mode="paper", side="buy", qty=100, limit=101, at=at("10:00").timestamp(), status="filled", filled=100, price=100))
            s.commit()
    risk.stop(close_all=True)
    t = trader.Trader(Feed())
    t.tick(at("10:00:03"))
    t.tick(at("10:00:06"))
    assert now_is(p).status == ("CLOSED" if status == "ORDER_PLACED" else "SKIPPED") and now_is(p).held == 0


# -- today's profit, and shares that split ---------------------------------------------------------------------------


def close(day: date, price: float, symbol: str = "SBIN") -> None:
    with session() as s:
        s.add(EquityDay(symbol=symbol, day=day, series="EQ", prev_close=price, open=price, high=price, low=price, close=price, volume=1, turnover_cr=1))
        s.commit()


def held_since_last_week(**kw: Any) -> TradePlan:
    return plan("OPEN", mode="paper", bought=100, held=100, entry_price=100, opened_at=at("10:00", DAY - timedelta(days=4)).timestamp(), last_at=at("10:00").timestamp(), **kw)


def test_the_days_loss_is_todays_and_not_the_whole_trades() -> None:
    close(DAY - timedelta(days=3), 180)
    held = held_since_last_week(last=140, stop_now=95)
    assert risk.state("paper")["pnl"] == pytest.approx(-4000, abs=10) and risk.limit_hit(risk.state("paper"))  # though it made 4,000 since it was bought
    kv_set("risk:limit:paper", None)
    plans.put(held.id, last=180)
    assert risk.state("paper")["pnl"] == pytest.approx(0, abs=1)
    plans.put(held.id, last=170, last_at=at("15:00", DAY - timedelta(days=3)).timestamp())  # not looked at today yet
    assert risk.state("paper")["pnl"] == 0


def test_the_days_loss_counts_what_was_sold_today_and_not_before() -> None:
    close(DAY - timedelta(days=3), 90)
    p = held_since_last_week(last=80, stop_now=70)
    plans.put(p.id, held=40)
    with session() as s:
        for n, (when, qty, price) in enumerate(((at("10:00", DAY - timedelta(days=3)), 30, 50.0), (at("10:00"), 30, 85.0))):
            s.add(PlanOrder(key=f"TB{p.id}X{n}", plan_id=p.id, leg="exit", mode="paper", side="sell", qty=qty, limit=0, at=when.timestamp(), status="filled", filled=qty, price=price))
        s.commit()
    assert risk.state("paper")["pnl"] == pytest.approx(30 * (85 - 90) + 40 * (80 - 90), abs=5)
    plans.put(p.id, status="CLOSED", held=0, pnl=-2000.0, closed_at=at("10:30").timestamp())
    before = 30 * 50 + 70 * 90 - 100 * 100
    assert risk.state("paper")["pnl"] == pytest.approx(-2000 - before, abs=100)  # its charges apart


def test_a_bonus_is_not_a_stop_and_a_restart_does_not_apply_it_twice(fake: Fake, quiet: list[str]) -> None:
    p, feed, tomorrow = plan(), Feed(), DAY + timedelta(days=1)
    trader.Trader(feed).tick(at("10:00"))
    with session() as s:
        s.add(CorporateAction(symbol="SBIN", ex_date=tomorrow, subject="Bonus 1:1"))
        s.commit()
    fake.book = {k: State("cancelled", broker_id=k) if x.status == "open" else x for k, x in fake.book.items()}
    with session() as s:
        for r in s.exec(select(PlanOrder)).all():
            r.broker_id = r.key
            s.add(r)
        s.commit()
    feed.price = feed.opened = 50
    for second in (0, 3):
        trader.Trader(feed).tick(at(f"09:16:0{second}", tomorrow))
    mine, real = now_is(p), copy_of(p)
    assert (mine.status, mine.held, mine.stop_now, mine.target) == ("OPEN", 200, 47.5, 55) and mine.entry_price == pytest.approx(50.025)
    assert (real.status, real.held, real.stop_now) == ("OPEN", 100, 47.5) and real.entry_price == pytest.approx(50.1)  # the new ones come later
    assert (fake.sent[-1].qty, fake.sent[-1].stop) == (100, 47.5) and any("Bonus 1:1" in x for x in quiet)
    feed.price = 47
    trader.Trader(feed).tick(at("10:00", tomorrow))
    assert now_is(p).status == "CLOSED" and -700 < now_is(p).pnl < -600


def test_a_split_and_a_bonus_on_one_day(fake: Fake) -> None:
    tomorrow = DAY + timedelta(days=1)
    with session() as s:
        s.add(CorporateAction(symbol="SBIN", ex_date=tomorrow, subject="Bonus 3:1"))
        s.add(CorporateAction(symbol="SBIN", ex_date=tomorrow, subject="Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share"))
        s.commit()
    held = {m: plan("OPEN", mode=m, bought=100, held=60, entry_price=100, stop_now=95, opened_at=at("10:00").timestamp()) for m in ("paper", "live")}
    t = trader.Trader(Feed())
    for p in held.values():
        assert not t._restated(now_is(p), None, at("09:15", tomorrow))  # no price yet
        assert t._restated(now_is(p), Quote(5, 5), at("09:16", tomorrow))
    mine, real = now_is(held["paper"]), now_is(held["live"])
    assert (mine.held, mine.bought, real.held, real.bought, real.stop_now) == (1200, 1240, 300, 340, 4.75)
    assert mine.bought * mine.entry_price == pytest.approx(10_000)  # what was paid stays what was paid
    assert real.bought * real.entry_price == pytest.approx(40 * 100 + 300 * 5)


def test_a_demerger_is_told_and_nothing_is_changed(quiet: list[str]) -> None:
    p, feed, tomorrow = plan(), Feed(), DAY + timedelta(days=1)
    trader.Trader(feed).tick(at("10:00"))
    with session() as s:
        s.add(CorporateAction(symbol="SBIN", ex_date=tomorrow, subject="Demerger"))
        s.commit()
    trader.Trader(feed).tick(at("09:16", tomorrow))
    trader.Trader(feed).tick(at("09:17", tomorrow))
    assert (now_is(p).held, now_is(p).stop) == (100, 95) and sum("Demerger" in x for x in quiet) == 1


def test_a_halted_stock_is_not_bought_while_others_trade(monkeypatch: pytest.MonkeyPatch) -> None:
    p, feed = plan(trigger="price", level=100), Feed()
    plan(symbol="B", ticker="NSE:B-EQ", at="14:00", sector="IT")
    price = {"NSE:SBIN-EQ": 99.5}
    monkeypatch.setattr(feed, "quotes", lambda names, now: {n: (Quote(price.get(n, 100), 100), 1.0 if n in price else now.timestamp()) for n in names})
    t = trader.Trader(feed)
    t.tick(at("10:00"))
    t.tick(at("10:03"))
    assert t._old("NSE:SBIN-EQ", at("10:03")) and now_is(p).last_at == at("10:00").timestamp()
    plans.put(p.id, level=99.2)
    t.tick(at("10:03:03"))
    assert now_is(p).status == "ARMED"
    price["NSE:SBIN-EQ"] = 99.6
    t.tick(at("10:03:06"))
    assert now_is(p).status == "OPEN"


def test_holding_days_need_no_downloaded_files() -> None:
    assert calendar.sessions(date(2027, 1, 22), date(2027, 1, 27)) == 3  # a weekend and Republic Day between


def fyers_client(answer: Callable[[httpx.Request], httpx.Response]) -> FyersOrders:
    return FyersOrders("APP-100", "tok", httpx.MockTransport(answer), 0)


def test_what_is_sent_to_fyers() -> None:
    asked: list[httpx.Request] = []
    def answer(r: httpx.Request) -> httpx.Response:
        asked.append(r)
        return httpx.Response(200, json={"s": "ok", "code": 1101, "message": "", "id": "808"})
    with fyers_client(answer) as api:
        assert api.place(Order("TB1E", "NSE:SBIN-EQ", "buy", 10, 812.38, False)) == State("open", broker_id="808")
        api.place(Order("TB1S1", "NSE:SBIN-EQ", "sell", 10, 0, True, 790.03))
    first, second = (json.loads(r.content) for r in asked)
    assert (asked[0].method, asked[0].url.path) == ("POST", "/api/v3/orders/sync")
    assert (first["type"], first["side"], first["productType"], first["limitPrice"], first["stopPrice"], first["orderTag"]) == (1, 1, "CNC", 812.35, 0, "TB1E")
    assert (second["type"], second["side"], second["productType"], second["limitPrice"], second["stopPrice"]) == (3, -1, "INTRADAY", 0, 790.0)


@pytest.mark.parametrize(("http", "body", "raises"), [(500, {"s": "error"}, True), (200, {"s": "ok", "code": 201}, True), (400, {"s": "error", "code": -99, "message": "no margin"}, False)])
def test_a_refusal_is_final_and_silence_is_not(http: int, body: dict[str, Any], raises: bool) -> None:
    with fyers_client(lambda r: httpx.Response(http, json=body)) as api:
        o = Order("TB1E", "NSE:SBIN-EQ", "buy", 10, 800, False)
        if raises:
            with pytest.raises(BrokerTimeout):
                api.place(o)
        else:
            assert api.place(o).status == "rejected" and "no margin" in api.place(o).message


def test_another_order_is_never_taken_for_this_one() -> None:
    row = {"id": "1", "orderDateTime": "04-Jan-2027 10:00:00", "symbol": "NSE:SBIN-EQ", "side": 1, "qty": 10, "filledQty": 4, "status": 6, "type": 1,
           "productType": "CNC", "tradedPrice": 800, "orderTag": "1:OTHER"}
    o = Order("TB1E", "NSE:SBIN-EQ", "buy", 10, 800, False)
    with fyers_client(lambda r: httpx.Response(200, json={"s": "ok", "orderBook": [row]})) as api:
        assert api.look(o, "") is None and api.look(o, "2") is None
        assert api.look(o, "1") == State("open", 4, 800, "1", "")


def test_price_steps() -> None:
    assert [tick(p) for p in (100, 240, 900, 4900, 9000, 30_000)] == [0.01, 0.05, 0.1, 0.5, 1.0, 5.0]
    assert on_tick(812.38) == 812.35 and on_tick(100.05) == 100.05


# -- over HTTP -------------------------------------------------------------------------------------------------------


def test_the_pages_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.main import create_app

    p = plan("DRAFT")
    with TestClient(create_app()) as c:
        assert c.get("/api/trade/live").status_code == 401 and c.post("/api/trade/stop", json={}).status_code == 401
        c.post("/api/auth/login", json={"pin": DEFAULT_AUTH_PIN})
        assert c.get("/api/trade/ideas").json()["ideas"] == [] and c.get("/api/trade/results").json()["paper"]["trades"] == 0
        assert c.get("/api/trade/plans").json()["plans"][0]["risk_rupees"] == 600
        assert c.patch(f"/api/trade/plans/{p.id}", json={"qty": 100_000}).status_code == 409
        assert c.post(f"/api/trade/plans/{p.id}/approve").status_code == 200 and now_is(p).status == "APPROVED"
        assert c.post(f"/api/trade/plans/{p.id}/confirm").status_code == 409 and c.post("/api/trade/plans/99/approve").status_code == 404
        assert c.post("/api/trade/stop", json={"close_all": True}).json()["stopped"] and not c.post("/api/trade/resume").json()["stopped"]
        assert c.post("/api/trade/mode", json={"mode": "live", "typed": "LIVE AUTO"}).status_code == 409
        assert c.patch("/api/settings", json={"changes": {"mode": "live"}}).status_code == 422


# -- the morning -----------------------------------------------------------------------------------------------------------


def test_the_guard_tells_when_no_one_watches(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import morning

    sent: list[str] = []
    monkeypatch.setattr(morning.notifier, "send", lambda s, subject, text: sent.append(text))
    assert morning.guard(at("09:00")) == ""  # nothing open, nothing planned
    held = plan("OPEN", mode="live", held=100)
    assert morning.guard(at("08:30")) == "" and morning.guard(at("15:20")) == ""
    first = morning.guard(at("08:50"))
    assert "trader is not running" in first and "log in to FYERS" in first and "1 real position has no stop" in first
    assert morning.guard(at("08:55")) == "" and morning.guard(at("09:05")) and len(sent) == 2
    monkeypatch.setattr(plans, "trader", lambda: {"up": True})
    assert morning.guard(at("10:00")) == ""  # the trader tells of the login itself
    monkeypatch.setattr(morning.calendar, "hours", lambda day: None)
    plans.put(held.id, held=1)
    assert morning.guard(at("10:30")) == ""


def test_the_morning_check_names_problems_and_news(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import morning

    sent: list[str] = []
    monkeypatch.setattr(morning, "today", lambda: DAY)
    monkeypatch.setattr(morning.notifier, "send", lambda s, subject, text: sent.append(text))
    monkeypatch.setattr(morning, "_announced", lambda since: {"SBIN": ["Resignation", "Resignation"], "OTHER": ["x"]})
    p = plan()
    assert "2 problems" in morning.check()  # no login, no trader
    assert now_is(p).news == "Resignation" and "log in to FYERS" in sent[0] and "trader is not running" in sent[0]
    kv_set("trader:beat", {"at": time.time(), "trouble": ""})
    def broken(since: object) -> None:
        raise BrokerError("x")
    monkeypatch.setattr(morning, "_announced", broken)
    assert "announcements could not be read" in morning.check()
