"""Reading and syncing NSE's files, on small copies in NSE's own formats."""

from __future__ import annotations

import io
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import httpx
import pytest
from sqlmodel import select

from app.core.db import session
from app.core.models import CorporateAction, Deal, EquityDay, Fetch, FnoDay, IndexMember, Metric, Security
from app.nse import datasets, sync, validate
from app.nse.client import NotPublished, NseClient
from app.research import prices

DAY = date(2026, 12, 23)
HEAD = ("SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, LAST_PRICE, CLOSE_PRICE, AVG_PRICE, "
        "TTL_TRD_QNTY, TURNOVER_LACS, NO_OF_TRADES, DELIV_QTY, DELIV_PER\n")


def bhavcopy(day: date, *rows: str) -> bytes:
    return (HEAD + "".join(r.replace("DAY", f"{day:%d-%b-%Y}") + "\n" for r in rows)).encode()


BOSCH = "BOSCHLTD, EQ, DAY, 54735.00, 2815.00, 3275.00, 2765.00, 3270.00, 3270.00, 3041.71, 6315862, 192110.01, 236268, 985477, 15.60"
BOND = "SGBJUN28, GB, DAY, 12377.00, 12377.00, 12377.00, 12217.00, 12262.00, 12274.00, 12274.00, 269, 33.00, 55, -, -"


def test_prices_are_read_and_only_shares_and_etfs_are_kept() -> None:
    (row,) = datasets.prices(bhavcopy(DAY, BOSCH, BOND), DAY)
    assert (row["symbol"], row["series"], row["close"], row["deliv_pct"]) == ("BOSCHLTD", "EQ", 3270.0, 15.6)
    assert row["turnover_cr"] == pytest.approx(1921.1001)


def test_another_days_file_is_never_taken_for_the_day_asked() -> None:
    """On a holiday NSE answers 200 with the last session's file."""
    with pytest.raises(NotPublished):
        datasets.prices(bhavcopy(DAY, BOSCH), DAY + timedelta(days=2))


def test_a_changed_format_is_an_error_not_zeros() -> None:
    with pytest.raises(KeyError):
        datasets.prices(bhavcopy(DAY, BOSCH).replace(b"CLOSE_PRICE", b"CLOSING"), DAY)


FO_HEAD = "TradDt,TckrSymb,XpryDt,StrkPric,OptnTp,ClsPric,PrvsClsgPric,UndrlygPric,OpnIntrst,ChngInOpnIntrst,TtlTradgVol,NewBrdLotQty\n"


def fo_file() -> bytes:
    rows = [
        "2026-12-23,NIFTY,2027-01-26,,,101,100,100,1100,100,50,65",
        "2026-12-23,NIFTY,2026-12-29,100,CE,3,3,100,500,0,9,65",
        "2026-12-23,NIFTY,2026-12-29,100,PE,2,3,100,1000,0,9,65",
        "2026-12-23,NIFTY,2026-12-29,110,CE,1,3,100,1500,0,0,65",
        "2026-12-23,NIFTY,2026-12-23,90,PE,0,0,100,7,0,9,65",  # expiring today: not the nearest one
    ]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("fo.csv", FO_HEAD + "\n".join(rows))
    return out.getvalue()


def test_futures_and_options_are_summed_up_per_underlying() -> None:
    (n,) = datasets.fno(fo_file(), DAY)
    assert (n["fut_close"], n["fut_change_pct"], n["fut_oi"], n["fut_oi_change_pct"]) == (101.0, 1.0, 1100, 10.0)
    assert n["expiry"] == date(2026, 12, 29) and n["pcr"] == pytest.approx(1007 / 2000, abs=1e-3)
    assert n["max_pain"] == 100  # nothing is paid there on either side
    assert 40 < n["atm_iv"] < 60  # a 2.5 straddle side on 100, six days out


def serve(files: dict[str, bytes]) -> NseClient:
    def answer(req: httpx.Request) -> httpx.Response:
        body = next((v for k, v in files.items() if k in str(req.url)), None)
        return httpx.Response(404) if body is None else httpx.Response(200, content=body)
    return NseClient(httpx.MockTransport(answer), pause=0)


def statuses(day: date) -> dict[str, str]:
    with session() as s:
        return {f.dataset: f.status for f in s.exec(select(Fetch).where(Fetch.day == day)).all()}


def test_a_holiday_is_closed_and_a_late_day_is_waited_for(monkeypatch: pytest.MonkeyPatch) -> None:
    client = serve({"sec_bhavdata_full": bhavcopy(DAY, BOSCH)})  # whatever the day, the same old file
    monkeypatch.setattr(sync, "today", lambda: DAY + timedelta(days=3))
    sync.sync_day(client, DAY + timedelta(days=1))
    sync.sync_day(client, DAY + timedelta(days=2))
    assert statuses(DAY + timedelta(days=1)) == {"prices": "closed"}
    assert statuses(DAY + timedelta(days=2)) == {"prices": "waiting"}


def test_a_stored_file_is_never_asked_for_again_and_a_missing_one_is(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sync, "today", lambda: DAY)
    sync.sync_day(serve({"sec_bhavdata_full": bhavcopy(DAY, BOSCH)}), DAY)
    assert statuses(DAY)["prices"] == "ok" and statuses(DAY)["fno"] == "waiting"
    sync.sync_day(serve({"BhavCopy_NSE_FO": fo_file()}), DAY)  # prices would 404 now, and is not asked for
    assert statuses(DAY)["prices"] == "ok" and statuses(DAY)["fno"] == "ok"
    with session() as s:
        assert s.get(FnoDay, ("NIFTY", DAY)) and s.get(EquityDay, ("BOSCHLTD", DAY))
    assert sync.read_raw("prices", DAY, "csv") == bhavcopy(DAY, BOSCH)


def test_a_gap_left_by_a_machine_that_was_off_is_looked_back_to(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sync, "today", lambda: DAY)
    assert sync.days_to_look_back(10, 400) == 10  # an empty database is filled by hand
    with session() as s:
        s.add_all([Fetch(dataset="prices", day=DAY - timedelta(days=n), status="ok" if n % 2 else "closed", at=0) for n in range(40) if n not in (5, 24, 25)])
        s.commit()
    assert sync.days_to_look_back(10, 400) == 26
    with session() as s:
        s.add_all([Fetch(dataset="prices", day=DAY - timedelta(days=n), status="closed", at=0) for n in (24, 25)])
        s.commit()
    assert sync.days_to_look_back(10, 400) == 10


def test_one_unreadable_file_is_recorded_and_does_not_stop_the_rest(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sync, "today", lambda: DAY)
    with pytest.raises(RuntimeError, match="indices"):
        sync.sync(1, serve({"sec_bhavdata_full": bhavcopy(DAY, BOSCH), "ind_close_all": b"garbage", "BhavCopy_NSE_FO": fo_file()}))
    assert statuses(DAY)["indices"] == "error" and statuses(DAY)["fno"] == "ok"


def test_lists_fill_their_own_columns_and_a_flag_is_cleared_when_it_ends() -> None:
    with session() as s:
        datasets.securities()(s, [{"symbol": "SAIL", "name": "Steel Authority", "kind": "stock"}])
        datasets.securities({"fno_ban": False})(s, [{"symbol": "SAIL", "fno_ban": True}, {"symbol": "UNLISTED", "fno_ban": True}])
        s.commit()
        assert s.get(Security, "SAIL").fno_ban and s.get(Security, "UNLISTED") is None
        datasets.securities({"fno_ban": False})(s, [])
        s.commit()
        s.expire_all()
        assert not s.get(Security, "SAIL").fno_ban and s.get(Security, "SAIL").name == "Steel Authority"


def test_a_days_deals_are_replaced_not_added_to() -> None:
    def rows(n: int) -> list[dict]:
        return [{"day": DAY, "kind": "bulk", "idx": i, "symbol": "X", "client": "c", "side": "buy", "qty": 1, "price": 1.0} for i in range(n)]
    with session() as s:
        datasets.store_deals(s, rows(3))
        datasets.store_deals(s, rows(2))
        s.commit()
        assert len(s.exec(select(Deal)).all()) == 2


def test_live_lists_carry_their_own_day_and_leave_out_what_has_no_number() -> None:
    def matched(symbol: str, series: str, iep: float) -> str:
        return f'{{"metadata": {{"symbol": "{symbol}", "series": "{series}", "iep": {iep}, "pChange": 0.19, "finalQuantity": 86009, "totalTurnover": 13363218}}}}'
    raw = f'{{"timestamp": "23-Dec-2026 09:09:18", "data": [{matched("TATASTEEL", "EQ", 155.37)}, {matched("QUIET", "EQ", 0)}, {matched("TRUST", "IV", 5)}]}}'.encode()
    (r,) = datasets.pre_open(raw, DAY + timedelta(days=2))  # asked for on a holiday
    assert (r["symbol"], r["day"], r["price"], round(r["turnover_cr"], 2)) == ("TATASTEEL", DAY, 155.37, 1.34)
    navs = b'{"navDate": "22-Dec-2026", "data": [{"symbol": "NIFTYBEES", "nav": "286.2223"}, {"symbol": "NEW", "nav": null}, {"symbol": "OLD", "nav": "-"}]}'
    assert datasets.etf_navs(navs, DAY) == [{"symbol": "NIFTYBEES", "day": DAY - timedelta(days=1), "nav": 286.2223}]
    short = b'{"SHORT_DEALS_DATA": [{"symbol": "ABB", "date": "22-Dec-2026", "qty": "1064"}]}'
    assert datasets.short_sales(short, DAY) == [{"symbol": "ABB", "day": DAY - timedelta(days=1), "qty": 1064}]


def test_a_stock_that_left_a_sector_is_dropped_from_it_only() -> None:
    head = b"Company Name,Industry,Symbol,Series,ISIN Code\n"
    with session() as s:
        for index, symbols in (("Nifty Metal", (b"SAIL", b"NMDC")), ("Nifty PSE", (b"NMDC",)), ("Nifty Metal", (b"SAIL",))):
            datasets.store_members(s, datasets.members(index)(head + b"".join(b"x,y," + x + b",EQ,z\n" for x in symbols), DAY))
        s.commit()
        assert {(m.index_name, m.symbol) for m in s.exec(select(IndexMember))} == {("Nifty Metal", "SAIL"), ("Nifty PSE", "NMDC")}


# -- splits and bonuses ------------------------------------------------------------------------------


def row(day: date, prev: float, close: float, adjusted: float | None = None) -> EquityDay:
    return EquityDay(symbol="X", day=day, series="EQ", prev_close=prev, open=close, high=close, low=close, close=close, volume=100,
                     turnover_cr=1, adj_prev_close=adjusted)


def test_old_prices_are_restated_by_the_exchanges_own_adjusted_close() -> None:
    """BOSCHLTD, 23 Dec 2026: a 5-for-1 split and a 3:1 bonus together. 54,735 became 2,736.75."""
    rows = [row(DAY - timedelta(days=1), 56_600, 54_735), row(DAY, 54_735, 3_270, adjusted=2_736.75)]
    before, after = prices.adjust(rows, {DAY: ["Face Value Split - From Rs 10/- Per Share To Rs 2/- Per Share", "Bonus 3:1"]})
    assert before.close == pytest.approx(2_736.75) and before.volume == pytest.approx(2_000)
    assert after.close == 3_270


def test_without_a_restated_close_the_actions_words_decide() -> None:
    rows = [row(DAY - timedelta(days=1), 100, 100), row(DAY, 100, 5)]
    before, _ = prices.adjust(rows, {DAY: ["Face Value Split - From Rs 10/- Per Share To Rs 2/- Per Share", "Bonus 3:1"]})
    assert before.close == pytest.approx(5)


def test_a_restated_close_without_an_action_is_not_a_split() -> None:
    """Thinly traded stocks have two different closes on ordinary days."""
    rows = [row(DAY - timedelta(days=1), 0.21, 0.21), row(DAY, 0.21, 0.21, adjusted=0.27)]
    assert prices.adjust(rows, {})[0].close == 0.21


def test_a_consolidation_during_a_suspension_is_read_from_the_previous_close() -> None:
    """CCAVENUE, October 2026: ten shares became one, and no corporate-action list says so."""
    before, after = prices.adjust([row(DAY - timedelta(days=7), 14.9, 13.83), row(DAY, 138.3, 130.05)], {})
    assert before.close == pytest.approx(138.3) and after.close == 130.05


def test_a_dividend_does_not_adjust() -> None:
    with session() as s:
        s.add_all([row(DAY - timedelta(days=1), 100, 100), row(DAY, 100, 98, adjusted=99)])
        s.add(CorporateAction(symbol="X", ex_date=DAY, subject="Interim Dividend - Re 1 Per Share"))
        s.commit()
    assert prices.load(DAY - timedelta(days=5))["X"][0].close == 100


@pytest.mark.parametrize(("subject", "factor"), [
    ("Face Value Split (Sub-Division) - From Rs 10/- Per Share To Re 1/- Per Share", 0.1),
    ("Bonus 1:1", 0.5), ("Bonus 3:2", 0.4), ("Rights 3:10 @ Premium Rs 50/-", 1.0), ("Demerger", 1.0),
])
def test_what_an_actions_words_say(subject: str, factor: float) -> None:
    assert prices.stated_factor(subject) == pytest.approx(factor)


# -- is the day whole ------------------------------------------------------------------------------


def test_a_cut_short_file_is_refused_and_asked_for_again(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sync, "today", lambda: DAY)
    with session() as s:
        s.add(Fetch(dataset="prices", day=DAY - timedelta(days=1), status="ok", rows=3, at=0))
        s.commit()
    sync.sync_day(serve({"sec_bhavdata_full": bhavcopy(DAY, BOSCH)}), DAY)
    assert statuses(DAY) == {"prices": "error"}
    assert sync.last_trading_day() == DAY - timedelta(days=1)
    whole = bhavcopy(DAY, BOSCH, BOSCH.replace("BOSCHLTD", "SBIN"), BOSCH.replace("BOSCHLTD", "TCS"))
    sync.sync_day(serve({"sec_bhavdata_full": whole}), DAY)
    assert statuses(DAY)["prices"] == "ok"


def test_a_symbol_in_the_file_twice_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sync, "today", lambda: DAY)
    sync.sync_day(serve({"sec_bhavdata_full": bhavcopy(DAY, BOSCH, BOSCH)}), DAY)
    assert statuses(DAY) == {"prices": "error"}


def test_a_large_stock_without_a_price_or_with_a_wild_one_is_told() -> None:
    with session() as s:
        s.add_all([IndexMember(index_name="Nifty 500", symbol=x) for x in ("X", "GONE", "WILD", "REIT")])
        s.add(EquityDay(**row(DAY - timedelta(days=1), 100, 100).model_dump() | {"symbol": "GONE"}))
        s.add_all([row(DAY, 100, 100), EquityDay(**row(DAY, 100, 60).model_dump() | {"symbol": "WILD"})])
        s.add_all([Metric(symbol=x, day=DAY, kind="stock", name=x, close=1, change_1d=c) for x, c in (("X", 1), ("WILD", -40), ("SMALL", 90))])
        s.commit()
    assert validate.doubts(DAY) == ["No price today: GONE", "Moved 25% or more, check for a corporate action: WILD -40%"]


def test_two_jobs_reading_nse_take_turns() -> None:
    inside, most = [], []

    def answer(_: httpx.Request) -> httpx.Response:
        inside.append(1)
        most.append(len(inside))
        time.sleep(0.02)
        inside.pop()
        return httpx.Response(200, content=b"x")
    clients = [NseClient(httpx.MockTransport(answer), pause=0) for _ in range(3)]
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda c: [c.get("https://nse") for _ in range(4)], clients))
    assert most == [1] * 12
