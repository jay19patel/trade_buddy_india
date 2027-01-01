"""The journal, the watchlist, company news and the PDF reports. NSE, FYERS and the mail server are pretended."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from datetime import date, datetime
from datetime import time as clock
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from app import journal, news, plans, reports, settings, watch, worker
from app.config import DEFAULT_AUTH_PIN
from app.core.db import kv_set, session
from app.core.models import EquityDay, EventLog, Metric, News, Report, Security, TradePlan, Watch
from app.errors import NotFound, Refused, Unavailable
from app.market import calendar
from app.market.calendar import IST
from app.notify import notifier
from app.settings import Settings
from app.triggers import Quote

DAY = date(2027, 1, 4)  # a Monday


def at(hhmm: str, day: date = DAY) -> datetime:
    return datetime.combine(day, clock.fromisoformat(hhmm), IST)


@pytest.fixture(autouse=True)
def told(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    out: list[str] = []
    monkeypatch.setattr(calendar, "today", lambda: DAY)
    monkeypatch.setattr(watch.notifier, "send", lambda s, subject, text: out.append(text))
    return out


@pytest.fixture
def web() -> Iterator[TestClient]:
    from app.main import create_app

    with TestClient(create_app()) as c:
        assert c.post("/api/auth/login", json={"pin": DEFAULT_AUTH_PIN}).status_code == 200
        yield c


def put(*rows: Any) -> None:
    with session() as s:
        s.add_all(rows)
        s.commit()


def trade(pnl: float, when: datetime, **kw: Any) -> TradePlan:
    p = TradePlan(**{
        "day": when.date(), "created": 0, "symbol": "SBIN", "ticker": "NSE:SBIN-EQ", "horizon": "swing", "strategy": "short_term_trend", "status": "CLOSED", "mode": "paper", "trigger": "time",
        "low": 99, "high": 101, "stop": 95, "target": 110, "target2": 115, "qty": 10, "bought": 10, "entry_price": 100, "exit_price": 100 + pnl / 10, "pnl": pnl, "closed_at": when.timestamp(),
        "reason": "target: sold at ₹110.00" if pnl > 0 else "stop: sold at ₹95.00",
    } | kw)
    put(p)
    return p


# -- the journal ---------------------------------------------------------------------------------------------


def test_a_week_runs_monday_to_sunday_and_keeps_paper_from_real_money() -> None:
    trade(999, at("23:59", date(2027, 1, 3)))
    won, lost = trade(100, at("00:00")), trade(-50, at("15:00", date(2027, 1, 8)))
    trade(-70, at("10:00"), mode="semi", paper_id=won.id)
    trade(999, at("00:00", date(2027, 1, 11)))
    journal.write(lost.id, "too early", "entry_jaldi")
    r = journal.review(date(2027, 1, 7))
    assert (r["week"], r["until"]) == (DAY, date(2027, 1, 10))
    assert (r["paper"]["trades"], r["paper"]["pnl"], r["real"]["trades"], r["real"]["pnl"]) == (2, 50, 1, -70)
    assert r["paper"]["avg_r"] == 0.5  # +2 and -1 times the 50 at risk
    assert [(m["mistake"], m["trades"], m["pnl"]) for m in r["paper"]["mistakes"]] == [("entry_jaldi", 1, -50)]
    rule = r["paper"]["rules"][0]
    assert (rule["trades"], rule["verdict"], rule["backtest_win_rate"]) == (3, "few", None)  # to the week's end, and too few to judge
    assert any("only 3." in x for x in r["paper"]["lessons"])


def test_a_rule_is_judged_from_thirty_trades() -> None:
    for i in range(30):
        trade(-10, at("10:00").replace(minute=i))
    assert journal.review(DAY)["paper"]["rules"][0]["verdict"] == "loses"


def test_only_a_finished_trade_takes_a_note(web: TestClient) -> None:
    done, open_ = trade(10, at("10:00")), trade(0, at("10:00"), status="OPEN")
    assert web.patch(f"/api/trade/journal/{done.id}", json={"note": " x ", "mistake": "other"}).status_code == 200
    assert (plans.get(done.id).note, plans.get(done.id).mistake) == ("x", "other")
    assert web.patch(f"/api/trade/journal/{open_.id}", json={"note": "x"}).status_code == 409
    assert web.patch(f"/api/trade/journal/{done.id}", json={"mistake": "nonsense"}).status_code == 422
    assert web.get("/api/trade/journal?week=2027-01-06").json()["paper"]["trades"] == 1


# -- the watchlist -------------------------------------------------------------------------------------------


class Feed:
    def __init__(self, price: float) -> None:
        self.price, self.asked = price, 0

    def quotes(self, names: list[str], now: datetime) -> dict[str, tuple[Quote, float]]:
        self.asked += 1
        return {n: (Quote(self.price, 100, None), 1) for n in names}


def stock(symbol: str = "SBIN", close: float = 100) -> None:
    put(Security(symbol=symbol), Metric(symbol=symbol, day=DAY, kind="stock", name="State Bank", close=close))


def test_only_a_known_stock_once_and_an_alert_on_the_far_side_of_the_price() -> None:
    stock()
    with pytest.raises(NotFound):
        watch.add("NOPE")
    watch.add(" sbin ")
    with pytest.raises(Refused):
        watch.add("SBIN")
    for above, below in ((99, None), (None, 101)):
        with pytest.raises(Refused):
            watch.save("SBIN", "", above, below)
    watch.save("SBIN", "breakout", 110, 90)
    assert [(w["symbol"], w["above"], w["below"], w["close"]) for w in watch.rows()] == [("SBIN", 110, 90, 100)]
    watch.remove("SBIN")
    assert watch.rows() == []


def test_a_live_alert_is_told_once_and_leaves_the_other_one(told: list[str]) -> None:
    stock()
    watch.add("SBIN")
    watch.save("SBIN", "breakout", 110, 90)
    feed = Feed(109.9)
    watch.look(feed, at("09:00"))
    assert feed.asked == 0  # before the opening
    watch.look(feed, at("10:00"))
    assert told == [] and watch.rows()[0]["last"] == 109.9
    feed.price = 110
    watch.look(feed, at("10:01"))
    watch.look(feed, at("10:02"))
    assert len(told) == 1 and "rose to ₹110.00" in told[0] and "breakout" in told[0]
    row = watch.rows()[0]
    assert (row["above"], row["below"]) == (None, 90) and "10:01" in row["hit"]


def test_the_evening_finds_what_was_missed_but_not_what_came_before_the_alert(told: list[str]) -> None:
    for symbol, set_at in (("OLD", at("20:00", date(2027, 1, 3))), ("SAMEDAY", at("14:00")), ("LATER", at("08:00", date(2027, 1, 5)))):
        put(Watch(symbol=symbol, added=0, above=110, set_at=set_at.timestamp()),
            EquityDay(symbol=symbol, day=DAY, series="EQ", prev_close=100, open=100, high=112, low=99, close=105, volume=1, turnover_cr=1))
    watch.evening(DAY)
    watch.evening(DAY)
    assert len(told) == 1 and told[0].startswith("OLD rose to")


# -- the news ------------------------------------------------------------------------------------------------


def announced(id: str, symbol: str, subject: str, when: str = "2027-01-04 10:00:00", **kw: Any) -> dict[str, Any]:
    return {"seq_id": id, "symbol": symbol, "sm_name": f"{symbol} Limited", "sort_date": when, "desc": subject, "attchmntText": "one line", "voiceSummary": None,
            "attchmntFile": "https://nsearchives.nseindia.com/x.pdf"} | kw


def nse(monkeypatch: pytest.MonkeyPatch, rows: list[dict[str, Any]]) -> None:
    monkeypatch.setattr(news.NseClient, "get", lambda self, url: json.dumps(rows).encode())


def test_news_is_kept_once_weighed_and_read_for_my_companies_first(monkeypatch: pytest.MonkeyPatch, web: TestClient) -> None:
    rows = [announced("1", "SBIN", "Outcome of Board Meeting", voiceSummary="Profit rose."), announced("2", "SBIN", "Trading Window"),
            announced("3", "TCS", "Bagging/Receiving of orders/contracts", attchmntFile="javascript:alert(1)")]
    nse(monkeypatch, rows)
    news.update()
    news.update()
    put(Watch(symbol="SBIN", added=0))
    mine = web.get("/api/news").json()
    assert [(n["id"], n["text"], n["weight"]) for n in mine["rows"]] == [("1", "Profit rose.", 2)] and mine["companies"] == 1
    assert len(web.get("/api/news?least=0").json()["rows"]) == 2
    everyone = web.get("/api/news?whose=all&least=2").json()["rows"]
    assert {n["symbol"]: n["url"] for n in everyone} == {"SBIN": "https://nsearchives.nseindia.com/x.pdf", "TCS": ""}  # only a web address is a link
    assert web.get("/api/news?whose=all&q=tcs").json()["rows"][0]["symbol"] == "TCS"


@pytest.mark.parametrize(("subject", "weight"), [("Credit Rating- New", 2), ("Demerger", 2), ("Press Release", 1), ("Analysts/Institutional Investor Meet/Con. Call Updates", 0), ("Copy of Newspaper Publication", 0)])
def test_a_subject_has_a_weight(subject: str, weight: int) -> None:
    assert news.weigh(subject) == weight


def test_news_is_read_a_page_at_a_time_and_none_is_lost(web: TestClient) -> None:
    put(*[News(id=str(n), symbol="A", at=at("10:00").timestamp(), subject="x", weight=1) for n in range(45)])  # one second: the order must still hold
    got = [web.get(f"/api/news?whose=all&page={p}").json() for p in (1, 2, 3)]
    assert [len(g["rows"]) for g in got] == [20, 20, 5] and got[0]["total"] == 45 and got[0]["pages"] == 3
    assert len({n["id"] for g in got for n in g["rows"]}) == 45
    assert web.get("/api/news?whose=all&page=99").json()["page"] == 3  # past the end is the last one
    assert web.get("/api/news?whose=all&q=none").json()["rows"] == []


def test_old_news_is_pruned() -> None:
    put(News(id="old", symbol="A", at=time.time() - 31 * 86_400, subject="x", weight=1), News(id="new", symbol="A", at=time.time(), subject="x", weight=1))
    worker.maintenance()
    with session() as s:
        assert s.exec(select(News.id)).all() == ["new"]


# -- the reports ---------------------------------------------------------------------------------------------


@pytest.fixture
def market(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reports.views, "market", lambda: {
        "day": DAY, "breadth": {"advances": 3, "declines": 1, "above_200d_pct": None}, "indices": [{"name": "Nifty 50", "close": 25000, "change_pct": None, "ret_1m": 1.2}]})
    monkeypatch.setattr(reports.views, "sectors", lambda: {"rows": [{"name": "Nifty IT", "phase": "leading", "score": 80, "ret_1m": 2}]})
    kv_set("ideas", {"day": "2027-01-04", "for_day": "2027-01-05", "mood": {"mood": "sideways", "advice": "Only the best setups", "parts": [{"text": "₹ – शेयर"}]}})


def test_the_days_pdf_is_made_listed_opened_and_mailed(market: None, web: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    trade(0, at("10:00"), day=date(2027, 1, 5), status="DRAFT")
    put(Watch(symbol="SBIN", added=0), News(id="1", symbol="SBIN", at=at("11:00").timestamp(), subject="Press Release", text="₹500 crore – “order”", weight=1))
    reports.daily(DAY)
    reports.daily(DAY)  # again: it replaces the first
    page = web.get("/api/reports").json()
    assert [(r["kind"], r["day"], r["mailed_at"]) for r in page["rows"]] == [("daily", "2027-01-04", None)] and "pdf" not in page["rows"][0] and page["to"] == []
    got = web.get("/api/reports/daily/2027-01-04.pdf")
    assert got.content.startswith(b"%PDF") and got.headers["content-type"] == "application/pdf" and "inline" in got.headers["content-disposition"]
    assert web.get("/api/reports/daily/2027-01-05.pdf").status_code == 404

    refused = web.post("/api/reports/daily/2027-01-04/email")
    assert refused.status_code == 503 and "not set up" in refused.json()["error"]
    sent: list[Any] = []

    class Smtp:
        def __init__(self, *a: Any, **k: Any) -> None: ...
        def __enter__(self) -> Smtp:
            return self
        def __exit__(self, *a: Any) -> None: ...
        def starttls(self, **k: Any) -> None: ...
        def send_message(self, msg: Any) -> None:
            sent.append(msg)
    monkeypatch.setattr(notifier.smtplib, "SMTP", Smtp)
    settings.save(Settings(email_to="me@example.com", email_smtp_host="smtp.example.com"))  # the automatic emails are off
    after = web.post("/api/reports/daily/2027-01-04/email").json()
    assert after["rows"][0]["mailed_to"] == "me@example.com" and after["rows"][0]["mailed_at"]
    attached = next(iter(sent[0].iter_attachments()))
    assert attached.get_filename() == "tradebuddy-daily-2027-01-04.pdf" and attached.get_content() == got.content


def test_a_failed_email_is_not_marked_as_sent(market: None, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*a: Any, **k: Any) -> None:
        raise OSError("down")
    monkeypatch.setattr(notifier.smtplib, "SMTP", broken)
    settings.save(Settings(email_to="me@example.com", email_smtp_host="smtp.example.com"))
    reports.daily(DAY)
    with pytest.raises(Unavailable):
        reports.mail("daily", DAY)
    assert reports.get("daily", DAY).mailed_at is None


def test_the_days_pdf_is_never_made_from_another_days_research(market: None) -> None:
    with pytest.raises(RuntimeError):
        reports.daily(date(2027, 1, 5))


def test_the_weeks_pdf_with_and_without_trades() -> None:
    reports.weekly(DAY)
    journal.write(trade(-50, at("10:00")).id or 0, "note – ₹", "stop_paas")
    trade(20, at("11:00"), mode="live")
    reports.weekly(date(2027, 1, 9))
    with session() as s:
        assert [(r.kind, r.day, r.pdf[:4]) for r in s.exec(select(Report)).all()] == [("weekly", DAY, b"%PDF")]
        assert [e.type for e in s.exec(select(EventLog)).all()] == ["ReportReady"] * 2
