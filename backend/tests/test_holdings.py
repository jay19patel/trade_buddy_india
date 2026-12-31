from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlmodel import select

from app import holdings
from app.core.db import kv_get, kv_set, session
from app.core.models import CorporateAction, Deposit, EquityDay, Fetch, FnoDay, Holding, Security
from app.errors import NotFound, Refused
from app.research import views

TODAY = date(2026, 12, 31)
SHARES = {k: b.share for k, b in holdings.BUCKETS.items()}


@pytest.fixture(autouse=True)
def market(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(holdings, "today", lambda: TODAY)
    with session() as s:
        s.add_all([Security(symbol="TCS", industry="IT"), Security(symbol="NIFTYBEES", kind="etf"), FnoDay(symbol="NIFTY", day=TODAY, spot=25_300, lot=65)])
        for back, close in ((2, 100.0), (1, 110.0), (0, 120.0)):
            day = TODAY - timedelta(days=back)
            s.add(Fetch(dataset="prices", day=day, status="ok", at=0))
            for symbol in ("TCS", "NIFTYBEES"):
                s.add(EquityDay(symbol=symbol, day=day, series="EQ", prev_close=close - 10, open=close, high=close + 1, low=close - 1, close=close, volume=1, turnover_cr=1))
        s.commit()
    monkeypatch.setattr(views, "contract", lambda *_: 150.0)
    holdings.deposit(100_000, TODAY)


def buy(bucket: str = "swing", symbol: str = "TCS", **kw: object) -> None:
    holdings.add(Holding(**{"bucket": bucket, "kind": "share", "symbol": symbol, "side": "buy", "qty": 50, "price": 100, "day": TODAY - timedelta(days=2)} | kw))  # type: ignore[arg-type]


def option(**kw: object) -> None:
    buy("options", "NIFTY", **{"kind": "call", "expiry": TODAY + timedelta(days=5), "strike": 25_300, "qty": 65, "price": 100} | kw)


def said() -> str:
    return "\n".join(t["text"] for t in holdings.overview()["todo"])


def test_the_money_adds_up() -> None:
    buy(stop=95)
    o = holdings.overview()
    assert (o["invested"], o["unrealised"], o["cash"], o["total"]) == (5_000, 1_000, 95_000, 101_000)
    swing = next(b for b in o["buckets"] if b["name"] == "swing")
    assert swing["value"] == 6_000 and swing["budget"] == 11_000 and swing["room"] == 5_000 and swing["trade_risk"] == pytest.approx(505)
    holdings.close(o["positions"][0]["id"], 120, TODAY, 50, qty=20)
    o = holdings.overview()
    assert o["realised"] == 350 and o["positions"][0]["qty"] == 30 and o["total"] == 100_950 and o["cash"] == 100_350 - 3_000


def test_a_split_after_buying_is_neither_a_loss_nor_a_stop() -> None:
    with session() as s:
        r = s.get(EquityDay, ("TCS", TODAY))
        assert r
        r.open, r.high, r.low, r.close, r.prev_close, r.adj_prev_close = 60, 61, 59, 60, 110, 54.95  # NSE rounds
        s.add_all([r, CorporateAction(symbol="TCS", ex_date=TODAY, subject="Bonus 1:1")])
        s.commit()
    buy(stop=95)
    p = holdings.overview()["positions"][0]
    assert (p["qty"], p["price"], p["stop"], p["pnl"]) == (100, 50, 47.5, 1_000) and "stop" not in said()
    holdings.move_levels(p["id"], 55, None)
    assert holdings.overview()["positions"][0]["stop"] == 55
    holdings.close(p["id"], 60, TODAY, 0, qty=40)
    o = holdings.overview()
    assert o["realised"] == 400 and o["positions"][0]["qty"] == 60 and o["total"] == 101_000


def test_options_and_short_positions() -> None:
    option()
    option(side="sell", margin=50_000, stop=140)
    bought, sold = sorted(holdings.overview()["positions"], key=lambda p: p["side"])
    assert bought["pnl"] == 3_250 and bought["risk"] == 6_500  # no stop: all of the premium
    assert sold["pnl"] == -3_250 and sold["used"] == 50_000 and sold["risk"] == 2_600
    assert "reached its stop of 140.00. Buy it back" in said()


def test_what_needs_doing() -> None:
    buy(stop=95, target=119)
    buy("intraday", stop=99, day=TODAY - timedelta(days=1))
    buy("short_term")
    option(expiry=TODAY + timedelta(days=1), stop=90)
    option(expiry=TODAY - timedelta(days=1))
    text = said()
    for part in ("reached its target of 119", "was an intraday trade and is still open", "has no stop", "expires on 01 Jan", "has expired", "TCS alone is", "ETFs: 0%"):
        assert part in text, part


def test_a_days_loss_limit() -> None:
    buy("intraday", day=TODAY, price=100, exit_price=75, exit_day=TODAY, stop=99)
    assert "No more trades today" in said()


def test_bought_today_before_the_close_is_not_priced_yet() -> None:
    with session() as s:
        for symbol in ("TCS", "NIFTYBEES"):
            s.delete(s.get(EquityDay, (symbol, TODAY)))
        s.delete(s.get(Fetch, ("prices", TODAY)))
        s.commit()
    buy(day=TODAY, price=130)
    o = holdings.overview()
    assert o["positions"][0]["last"] is None and o["unpriced"] == 1 and o["total"] == 100_000


@pytest.mark.parametrize(("trade", "why"), [
    ({"bucket": "etf"}, "does not belong"), ({"side": "sell"}, "only intraday"), ({"stop": 101}, "losing side"), ({"stop": 95, "target": 90}, "wrong way"),
    ({"day": TODAY + timedelta(days=1)}, "future"), ({"kind": "call"}, "belong in Intraday or Options"), ({"bucket": "options", "symbol": "NIFTY", "kind": "future", "expiry": TODAY}, "margin"),
])
def test_a_trade_that_cannot_be_is_refused(trade: dict[str, object], why: str) -> None:
    with pytest.raises(Refused, match=why):
        buy(**trade)  # type: ignore[arg-type]
    with pytest.raises(NotFound):
        buy(symbol="NOPE")


def test_a_plan_over_100_percent_is_refused() -> None:
    with pytest.raises(Refused, match="add up to"):
        holdings.save_shares(SHARES | {"etf": 60}, past=False)


def given() -> dict[str, float]:
    return {b["name"]: b["deposited"] for b in holdings.overview()["buckets"]}


def test_each_deposit_is_split_by_the_shares_of_its_day() -> None:
    holdings.save_shares(SHARES | {"etf": 25, "swing": 30}, past=False)
    holdings.deposit(10_000, TODAY)
    o = holdings.overview()
    assert o["deposited"] == 110_000 and [d["amount"] for d in o["deposits"]] == [10_000, 100_000]
    assert given()["etf"] == 45_000 + 2_500 and given()["swing"] == 10_000 + 3_000
    holdings.save_shares(SHARES, past=True)
    assert given()["etf"] == 49_500 and given()["swing"] == 11_000
    holdings.remove_deposit(o["deposits"][0]["id"])
    assert holdings.overview()["deposited"] == 100_000


def test_only_free_money_can_be_taken_out() -> None:
    buy(qty=600)
    with pytest.raises(Refused, match="only ₹40,000 is free"):
        holdings.deposit(-50_000, TODAY)
    holdings.deposit(-10_000, TODAY)
    assert holdings.overview()["cash"] == 30_000 and given()["etf"] == 40_500


def test_the_single_amount_of_before_becomes_the_first_deposit_once() -> None:
    with session() as s:
        s.delete(s.exec(select(Deposit)).one())
        s.commit()
    kv_set("portfolio", {"capital": 10_000.0, "shares": SHARES | {"etf": 40}})
    holdings.carry_over()
    holdings.carry_over()
    o = holdings.overview()
    assert o["deposited"] == 10_000 and len(o["deposits"]) == 1 and given()["etf"] == 4_000 and "capital" not in kv_get("portfolio")
