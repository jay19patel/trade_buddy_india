"""The FYERS account, against its documented answers. The samples are from https://fyers.in/api-docs/v3/."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from sqlmodel import select

from app import holdings, settings
from app.brokers import account, demo, fyers
from app.brokers.fyers import IST, Fyers, contract
from app.brokers.trips import Fill, match
from app.core.db import kv_get, kv_set, session
from app.core.models import BrokerOrder, BrokerTrade, CorporateAction, EquityDay, FnoDay, Holding
from app.errors import BrokerError, Refused, Unavailable

TODAY = date(2026, 12, 30)  # a Wednesday
DAY = "30-Dec-2026"

ORDER = {
    "clientId": "X", "exchange": 10, "fyToken": "1", "id": "23080444447604", "id_fyers": "c6697c04", "offlineOrder": False, "source": "W", "status": 2,
    "type": 1, "pan": "", "limitPrice": 8.1, "productType": "INTRADAY", "qty": 1, "disclosedQty": 0, "remainingQuantity": 0, "segment": 10,
    "symbol": "NSE:IDEA-EQ", "orderDateTime": f"{DAY} 13:01:42", "side": 1, "orderValidity": "DAY", "stopPrice": 0, "tradedPrice": 8.1, "filledQty": 1,
    "exchOrdId": "1100000024706527", "message": "", "slNo": 1, "orderTag": "1:breakout", "takeProfit": 0, "stopLoss": 0,
}
PAST_ORDER = {
    "symbol": "NSE:IDEA-EQ", "clientId": "X", "id_fyers": "26020100012037", "exchOrdId": "603210324081559", "exchange": 10, "segment": 10, "instrument": 0,
    "description": "IDEA", "trade_date_time": 1769920009000, "trade_date ": "01-02-2026 09:56:49", "transaction_type": "SELL", "product_type": "Overnight",
    "status": "Executed", "ordertype": "Limit", "qty": 1, "tradedqty": 1, "traded_price": 15013, "limit_price": 15013, "ord_source": "Mobile", "rejection_reason": "",
}
POSITION = {
    "netQty": 1, "qty": 1, "avgPrice": 72256.0, "netAvg": 71856.0, "side": 1, "productType": "MARGIN", "realized_profit": 400.0, "unrealized_profit": 461.0,
    "pl": 861.0, "ltp": 72717.0, "buyQty": 2, "buyAvg": 72256.0, "sellQty": 1, "sellAvg": 72656.0, "segment": 20, "symbol": "MCX:SILVERMIC26AUGFUT",
}
HOLDING = {
    "costPrice": 6.48, "id": 0, "symbol": "NSE:IDEA-EQ", "isin": "INE669E01016", "quantity": 3, "exchange": 10, "segment": 10, "qty_t1": 0,
    "remainingQuantity": 3, "pl": 4.26, "ltp": 7.9, "marketVal": 23.7, "holdingType": "HLD",
}
FUNDS = [{"id": i, "title": t, "equityAmount": a, "commodityAmount": 0} for i, t, a in (
    (1, "Total Balance", 58.15), (2, "Utilized Amount", 0.3), (10, "Available Balance", 57.85))]


def trade(symbol: str, side: int, qty: float, price: float, at: str = f"{DAY} 10:00:00", product: str = "INTRADAY", n: int = 1, order: str = "", **kw: Any) -> dict[str, Any]:
    return {
        "clientId": "X", "orderDateTime": at, "orderNumber": order or f"o{n}", "exchangeOrderNo": "1", "exchange": 10, "side": side,
        "segment": 11 if symbol.endswith(("CE", "PE", "FUT")) else 10, "productType": product, "tradedQty": qty, "tradePrice": price, "tradeValue": qty * price,
        "tradeNumber": str(n), "row": n, "symbol": symbol, "orderTag": "1:Untagged"} | kw


class Server:
    """FYERS, as far as this app talks to it."""

    def __init__(self) -> None:
        self.answers: dict[str, dict[str, Any]] = {
            "/validate-authcode": {"access_token": "day-token", "refresh_token": "r"}, "/funds": {"fund_limit": FUNDS}, "/positions": {"netPositions": [POSITION], "overall": {}},
            "/holdings": {"holdings": [HOLDING], "overall": {}}, "/orders": {"orderBook": [ORDER]}, "/tradebook": {"tradeBook": []},
            "/order-history": {"data": []}, "/trade-history": {"data": []}, "/charges-history": {"data": []},
        }
        self.asked: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        answer = self.answers[request.url.path.removeprefix("/api/v3")]
        return httpx.Response(answer.get("http", 200), json={"s": "ok", "code": 200, "message": ""} | answer)

    def paths(self) -> list[str]:
        return [r.url.path.removeprefix("/api/v3") for r in self.asked]


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Iterator[Server]:
    fake, init = Server(), Fyers.__init__
    monkeypatch.setattr(Fyers, "__init__", lambda self, app_id, token="", **_: init(self, app_id, token, httpx.MockTransport(fake), 0))
    monkeypatch.setattr(account, "today", lambda: TODAY)
    monkeypatch.setattr(holdings, "today", lambda: TODAY)
    settings.save(settings.apply_changes(settings.load(), {"fyers_app_id": "APP-100", "fyers_secret": "s3cret"}))
    yield fake


def log_in() -> None:
    state = parse_qs(urlsplit(account.login_url()).query)["state"][0]
    account.connect(f"https://trade.fyers.in/done?s=ok&code=200&auth_code=abc&state={state}")


def stored(*rows: dict[str, Any]) -> None:
    account._add(BrokerTrade, [fyers.trade(r) for r in rows])


# -- the login ------------------------------------------------------------------------------------------


def test_a_login_is_finished_only_with_the_state_made_for_it_and_only_once(server: Server) -> None:
    url = account.login_url()
    assert "s3cret" not in url and parse_qs(urlsplit(url).query)["client_id"] == ["APP-100"]
    with pytest.raises(Refused):
        account.connect("https://trade.fyers.in/done?auth_code=abc&state=somebody-elses")
    with pytest.raises(Refused):
        account.connect("abc")
    assert not server.asked and not account.status()["connected"]
    log_in()
    sent = json.loads(server.asked[0].content)
    assert sent == {"grant_type": "authorization_code", "code": "abc", "appIdHash": hashlib.sha256(b"APP-100:s3cret").hexdigest()}
    assert account.status()["connected"]
    with pytest.raises(Refused):
        account.connect("https://trade.fyers.in/done?auth_code=abc&state=")


def test_the_ip_to_register_is_an_address_or_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def says(text: str, status: int = 200) -> None:
        monkeypatch.setattr(fyers, "_ipv4", lambda: httpx.MockTransport(lambda _: httpx.Response(status, text=text)))
    says("203.0.113.7\n")
    assert fyers.public_ip() == "203.0.113.7"
    for text, status in (("<html>busy</html>", 200), ("203.0.113.7", 500)):
        says(text, status)
        with pytest.raises(Unavailable):
            fyers.public_ip()


def test_a_login_ends_at_half_past_six() -> None:
    def at(*when: int) -> float:
        return datetime(2026, 12, *when, tzinfo=IST).timestamp()
    assert account._ends(at(30, 9, 0)) == at(31, 6, 30)
    assert account._ends(at(30, 5, 0)) == at(30, 6, 30)


def test_no_secret_leaves_the_process(server: Server) -> None:
    log_in()
    account.refresh()
    said = json.dumps([account.status(), settings.load().public(), account.orders("", 1, 20), account.trades()], default=str)
    assert "day-token" not in said and "s3cret" not in said


def test_only_reads_are_possible(server: Server) -> None:
    log_in()
    account.refresh()
    account.sync_history()
    assert {(r.method, r.url.path.removeprefix("/api/v3")) for r in server.asked if r.method != "GET"} == {("POST", "/validate-authcode")}


# -- asking ---------------------------------------------------------------------------------------------


def test_today_is_read_and_not_asked_for_twice(server: Server) -> None:
    log_in()
    assert account.refresh() == "" and account.refresh() == ""
    assert server.paths().count("/funds") == 1
    assert server.asked[-1].headers["authorization"] == "APP-100:day-token" and server.asked[-1].headers["version"] == "3"
    s = account.status()
    assert s["funds"] == {"total": 58.15, "used": 0.3, "available": 57.85}
    p, h = s["positions"][0], s["holdings"][0]
    assert (p["name"], p["side"], p["realised"], p["unrealised"], p["pnl"]) == ("SILVERMIC Aug 26 future", "long", 400, 461, 861)
    assert h["invested"] == pytest.approx(19.44) and h["pnl"] == 4.26


def test_an_ended_login_is_forgotten_and_too_many_requests_stop_the_asking(server: Server) -> None:
    log_in()
    server.answers["/funds"] = {"http": 429, "s": "error", "code": -429, "message": "request limit reached"}
    assert "too many" in account.refresh()
    asked = len(server.asked)
    until = kv_get("broker:pause")
    assert "fewer requests" in account.refresh() and len(server.asked) == asked  # nothing was sent
    assert kv_get("broker:pause") == until  # and being told so does not make the wait longer
    with pytest.raises(BrokerError, match="fewer requests"):
        account.client(urgent=True)
    kv_set("broker:pause", until - account.URGENT_PAUSE)
    account.client(urgent=True)  # the trader goes on after a minute
    with pytest.raises(BrokerError, match="fewer requests"):
        account.client()
    kv_set("broker:pause", None)
    server.answers["/funds"] = {"http": 401, "s": "error", "code": -8, "message": "Your token has expired"}
    assert "did not accept" in account.refresh()
    assert not account.status()["connected"] and kv_get("broker:token") is None


def test_a_changed_format_is_an_error_and_keeps_what_was_there(server: Server) -> None:
    log_in()
    account.refresh()
    before = kv_get("broker:now")
    kv_set("broker:now", before | {"at": 0})
    server.answers["/positions"] = {"netPositions": [{k: v for k, v in POSITION.items() if k != "pl"}]}
    assert "changed its format" in account.refresh()
    assert account.status()["positions"] == before["positions"]


def test_history_is_read_by_financial_year_page_by_page_and_then_only_what_is_new(server: Server) -> None:
    log_in()
    account.sync_history()
    spans = [(r.url.params["from_date"], r.url.params["to_date"]) for r in server.asked if r.url.path.endswith("trade-history")]
    assert spans == [("2024-04-01", "2025-03-31"), ("2025-04-01", "2026-03-31"), ("2026-04-01", "2026-12-30")]
    server.asked.clear()
    account.sync_history()
    assert [r.url.params["from_date"] for r in server.asked if r.url.path.endswith("trade-history")] == ["2026-12-23"]


def test_one_failed_report_does_not_hold_up_the_others(server: Server) -> None:
    log_in()
    server.answers["/order-history"] = {"http": 500, "s": "error", "code": 500, "message": "down"}
    server.answers["/charges-history"] = {"data": [{"total": 9.17, "trade_date": 1778544000000}]}
    with pytest.raises(BrokerError, match="orders"):
        account.sync_history()
    assert set(kv_get("broker:history")) == {"trades", "charges"}
    assert account.trades()["charged_to"] == date(2026, 5, 12)


def test_the_same_fill_or_order_from_today_and_from_the_history_is_kept_once(server: Server) -> None:
    log_in()
    book = trade("NSE:PNB-EQ", 1, 10, 32.7, product="CNC", orderTag="1:breakout")
    server.answers["/tradebook"] = {"tradeBook": [book]}
    pending = ORDER | {"status": 6, "filledQty": 0}
    server.answers["/orders"] = {"orderBook": [pending]}
    account.refresh()
    server.answers["/trade-history"] = {"data": [{
        "symbol": "NSE:PNB-EQ", "orderDateTime": f"{DAY} 10:00:00", "orderNumber": "o1", "tradeNumber": "1", "side": 1, "segment": 10,
        "product_type": "Overnight", "traded_qty": 10, "trade_price": 32.7, "trade_value": 327}]}
    server.answers["/order-history"] = {"data": [PAST_ORDER, PAST_ORDER | {"exchOrdId": ORDER["exchOrdId"], "id_fyers": "other"}]}
    account.sync_history()
    with session() as s:
        assert [(t.product, t.tag) for t in s.exec(select(BrokerTrade)).all()] == [("CNC", "breakout")]
        both = {o.id: (o.status, o.tag) for o in s.exec(select(BrokerOrder)).all()}
    assert both == {ORDER["id"]: ("filled", "breakout"), "26020100012037": ("filled", "")}
    page = account.orders("filled", 9, 1)
    assert page["total"] == 2 and page["page"] == 2 and page["rows"][0]["at"] == 1769920009


# -- what a symbol and a fill mean ----------------------------------------------------------------------


@pytest.mark.parametrize(("symbol", "label", "kind"), [
    ("NSE:SBIN-EQ", "SBIN", "share"), ("NSE:BAJAJ-AUTO-EQ", "BAJAJ-AUTO", "share"), ("BSE:ACC-A", "ACC", "share"),
    ("NSE:NIFTY20OCTFUT", "NIFTY Oct 20 future", "future"), ("NSE:NIFTY20OCT11000CE", "NIFTY Oct 20 11000 call", "call"),
    ("NSE:NIFTY2010811000CE", "NIFTY 08 Jan 20 11000 call", "call"), ("NSE:NIFTY20D1025000PE", "NIFTY 10 Dec 20 25000 put", "put"),
    ("NSE:360ONE26JANFUT", "360ONE Jan 26 future", "future"), ("NSE:M&M26JAN80.5PE", "M&M Jan 26 80.5 put", "put"),
])
def test_symbols(symbol: str, label: str, kind: str) -> None:
    c = contract(symbol)
    assert (c.label, c.kind) == (label, kind)


def fill(buy: bool, qty: float, price: float, at: int, **kw: Any) -> Fill:
    return Fill(**{"key": "X", "symbol": "X", "at": at, "day": TODAY + timedelta(days=at // 100), "buy": buy, "qty": qty, "value": qty * price,  # type: ignore[arg-type]
                   "intraday": True, "can_short": True} | kw)


def test_fills_are_matched_oldest_first_and_a_flip_opens_the_other_way() -> None:
    trips, left, _ = match([fill(True, 10, 100, 1), fill(True, 10, 110, 2), fill(False, 15, 120, 3, charges=15), fill(False, 10, 130, 4), fill(True, 5, 125, 5)])
    assert [(t.long, t.qty, round(t.pnl, 2)) for t in trips] == [(True, 15, 235), (True, 5, 100), (False, 5, 25)]
    assert not left


def test_a_carried_over_intraday_position_is_closed_by_a_delivery_sale_and_an_unknown_one_is_left_out() -> None:
    carry = {"intraday": False, "can_short": False}
    trips, left, unmatched = match([fill(True, 10, 100, 1), fill(False, 10, 120, 101, **carry), fill(False, 5, 120, 102, **carry)])
    assert [t.pnl for t in trips] == [200] and not left and unmatched == 1


def test_an_intraday_trade_does_not_touch_the_same_share_held_for_long() -> None:
    trips, left, _ = match([fill(True, 10, 100, 1, intraday=False, can_short=False), fill(True, 5, 200, 101), fill(False, 5, 210, 102)])
    assert [t.pnl for t in trips] == [50] and [x.qty for x in left] == [10]


# -- the finished trades --------------------------------------------------------------------------------


def test_trades_carry_their_charges_strategy_market_and_hour(server: Server) -> None:
    stored(
        trade("NSE:SBIN-EQ", 1, 6, 100, n=1, order="a"), trade("NSE:SBIN-EQ", 1, 4, 100, n=2, order="a"), trade("NSE:SBIN-EQ", -1, 10, 110, f"{DAY} 14:20:00", n=3),
        trade("NSE:NIFTY26D3125000CE", -1, 65, 100, n=4), trade("NSE:NIFTY26D3125000CE", 1, 65, 80, f"{DAY} 11:00:00", n=5),
    )
    account._save_charges([{"total": 138.0, "trade_date": int(datetime(2026, 12, 30, tzinfo=IST).timestamp() * 1000)}], TODAY, TODAY)
    got = account.trades()
    option, share = sorted(got["trades"], key=lambda t: t["market"])
    assert (share["strategy"], share["market"], share["hour"], share["side"], share["qty"]) == ("intraday", "NSE shares", 14, "long", 10)
    assert (option["strategy"], option["market"], option["side"], option["ret"]) == ("options", "NSE F&O", "short", None)
    assert option["charges"] + share["charges"] == pytest.approx(138) and share["charges"] == pytest.approx(138 * 2100 / 13800)
    assert share["pnl"] == pytest.approx(100 - share["charges"]) and got["charged_to"] == TODAY


def test_how_long_a_share_was_held_says_which_bucket_unless_it_was_tagged(server: Server) -> None:
    for n, (name, bought, tag) in enumerate((("A", "20-Dec-2026", ""), ("B", "01-Jul-2026", ""), ("C", "01-Jan-2025", ""), ("D", "20-Dec-2026", "1:momentum"))):
        stored(trade(f"NSE:{name}-EQ", 1, 1, 10, f"{bought} 10:00:00", "CNC", 2 * n, orderTag=tag), trade(f"BSE:{name}-A", -1, 1, 12, f"{DAY} 10:00:00", "CNC", 2 * n + 1))
    assert {t["symbol"]: t["strategy"] for t in account.trades()["trades"]} == {"A": "swing", "B": "short_term", "C": "long_term", "D": "momentum"}


def test_a_split_between_buying_and_selling_is_not_a_loss(server: Server) -> None:
    with session() as s:
        for d, close, prev, restated in ((date(2026, 12, 28), 100, 100, None), (date(2026, 12, 29), 51, 100, 50.0), (date(2026, 12, 30), 55, 51, None)):
            s.add(EquityDay(symbol="TCS", day=d, series="EQ", prev_close=prev, open=close, high=close, low=close, close=close, volume=1, turnover_cr=1, adj_prev_close=restated))
        s.add(CorporateAction(symbol="TCS", ex_date=date(2026, 12, 29), subject="Face Value Split From Rs 10 To Rs 5"))
        s.commit()
    stored(trade("NSE:TCS-EQ", 1, 10, 100, "28-Dec-2026 10:00:00", "CNC", 1), trade("NSE:TCS-EQ", -1, 20, 55, f"{DAY} 10:00:00", "CNC", 2))
    got = account.trades()
    assert [(t["qty"], t["entry"], t["pnl"]) for t in got["trades"]] == [(20, 50, 100)] and got["unmatched"] == 0


def test_an_option_held_to_expiry_ends_at_what_it_was_worth(server: Server) -> None:
    with session() as s:
        s.add_all([FnoDay(symbol="NIFTY", day=date(2026, 12, 29), spot=25_100, lot=65, expiry=date(2027, 1, 5)), FnoDay(symbol="NIFTY", day=date(2026, 11, 24), spot=24_000, lot=65, expiry=date(2026, 11, 24))])
        s.commit()
    stored(
        trade("NSE:NIFTY26D2925000CE", 1, 65, 40, "28-Dec-2026 10:00:00", "MARGIN", 1), trade("NSE:NIFTY26NOV25000CE", 1, 65, 40, "20-Nov-2026 10:00:00", "MARGIN", 2),
        trade("BSE:SENSEX26D2485000CE", 1, 20, 40, "23-Dec-2026 10:00:00", "MARGIN", 3), trade("NSE:NIFTY27JAN25000CE", 1, 65, 40, "28-Dec-2026 10:00:00", "MARGIN", 4),
    )
    got = account.trades()
    assert [(t["day"], t["pnl"], t["expired"], t["hour"]) for t in got["trades"]] == [("2026-12-29", 65 * 60, True, None), ("2026-11-24", -65 * 40, True, None)]
    assert got["unsettled"] == 1  # SENSEX: its close is not among NSE's files; January's is still open


def test_trades_entered_by_hand_are_there_without_a_broker() -> None:
    with session() as s:
        s.add(Holding(bucket="swing", kind="share", symbol="TCS", side="buy", qty=10, price=100, day=date(2026, 12, 1), exit_price=110, exit_day=date(2026, 12, 9), charges=5))
        s.commit()
    [t] = account.trades()["trades"]
    assert (t["source"], t["pnl"], t["day"], t["hour"], t["strategy_label"]) == ("hand", 95, "2026-12-09", None, "Swing")
    assert account.refresh() == "" and not account.status()["configured"]


def test_demo_data_says_so_and_a_real_login_removes_it(server: Server) -> None:
    with pytest.raises(Refused, match="NSE prices"):
        demo.fill()
    with session() as s:
        for name in {*demo.INTRADAY, *(h[0] for h in demo.HELD), *(x[0] for x in demo.SWINGS)}:
            for back in range(demo.SESSIONS):
                s.add(EquityDay(symbol=name, day=TODAY - timedelta(days=back), series="EQ", prev_close=100, open=100, high=103, low=99, close=102, volume=1, turnover_cr=1))
        s.commit()
    demo.fill()
    demo.fill()  # again replaces it
    assert account.status()["demo"] and len(account.status()["positions"]) == 3
    assert len({t["strategy"] for t in account.trades()["trades"]}) >= 3 and account.trades()["unmatched"] == 0
    log_in()
    assert not account.status()["demo"] and account.trades()["trades"] == [] and account.orders("", 1, 20)["total"] == 0
    stored(trade("NSE:SBIN-EQ", 1, 1, 100))
    with pytest.raises(Refused, match="real"):
        demo.fill()
    demo.clear()  # nothing to do: a real account is never emptied
    with session() as s:
        assert len(s.exec(select(BrokerTrade)).all()) == 1
