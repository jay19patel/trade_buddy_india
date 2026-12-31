from __future__ import annotations

import math
from datetime import date, timedelta

import pytest
from sqlmodel import select

from app.core.db import session
from app.core.models import CashFlow, EquityDay, EtfNav, Fetch, IndexDay, IndexMember, Metric, ParticipantDay, PreOpen, Security
from app.errors import NotFound, Refused
from app.nse import datasets
from app.research import compute, insights, portfolio, report, screens, views
from app.research.compute import beta, drawdown
from app.research.prices import Bar

LAST = date(2026, 12, 30)


def seed(symbol: str, closes: list[float], kind: str = "stock", last: date = LAST, **sec: object) -> None:
    with session() as s:
        s.merge(Security(symbol=symbol, name=f"{symbol} Ltd", kind=kind, **sec))
        for i, c in enumerate(closes):
            day = last - timedelta(days=len(closes) - 1 - i)
            s.merge(EquityDay(symbol=symbol, day=day, series="EQ", prev_close=closes[max(0, i - 1)], open=c, high=c * 1.01, low=c * 0.99, close=c,
                              volume=1000, turnover_cr=200, deliv_pct=50))
            s.merge(Fetch(dataset="prices", day=day, status="ok", at=0))
        s.commit()


def rising(n: int = 260, wobble: float = 0.004, phase: float = 0.0) -> list[float]:
    return [100 * 1.001**i * (1 + wobble * math.sin(i * 1.7 + phase)) for i in range(n)]


def test_a_securitys_numbers() -> None:
    seed("UP", rising(), industry="Power", mcap_cr=9000, pe=20)
    with session() as s:
        s.add_all([IndexDay(name="Nifty 50", day=LAST - timedelta(days=i), close=100 + i % 3) for i in range(260)])
        s.commit()
    assert "1 securities measured" in compute.rebuild()
    with session() as s:
        m = s.get(Metric, "UP")
    assert m.ret_1m == pytest.approx(2.1, abs=1) and m.ret_1y == pytest.approx(28, abs=2)
    assert m.close > m.sma20 > m.sma50 > m.sma200 and m.volume_ratio == 1 and m.from_high == pytest.approx(-1, abs=0.6)
    assert m.beta is not None and m.max_dd <= 0


def test_a_number_without_enough_history_is_absent_not_wrong() -> None:
    seed("NEW", rising(30))
    compute.rebuild()
    with session() as s:
        m = s.get(Metric, "NEW")
    assert m.ret_1m is not None and (m.ret_3m, m.sma200, m.vol_1y, m.from_high, m.beta) == (None,) * 5
    assert (m.swing, m.short_term, m.long_term) == (None,) * 3


def test_a_stock_that_did_not_trade_on_the_last_day_is_left_out() -> None:
    seed("LIVE", rising(30))
    seed("GONE", rising(30), last=LAST - timedelta(days=5))
    compute.rebuild()
    with session() as s:
        assert [m.symbol for m in s.exec(select(Metric)).all()] == ["LIVE"]


def test_drawdown_and_beta_against_known_answers() -> None:
    assert drawdown([100, 120, 90, 130]) == -25
    index = {LAST + timedelta(days=i): 100 * (1.01 if i % 2 else 1.0) for i in range(80)}
    bars = [Bar(d, 0, 0, 0, 100 * (1 + 2 * (v / 100 - 1)), 1, 1, None) for d, v in index.items()]
    assert beta(bars, index) == pytest.approx(2, abs=0.05)


def metric(symbol: str, **changes: object) -> Metric:
    base = {
        "symbol": symbol, "day": LAST, "kind": "stock", "name": symbol, "close": 110.0, "sma20": 105.0, "sma50": 100.0, "sma200": 90.0, "rsi": 60.0,
        "atr_pct": 2.0, "vol_1y": 25.0, "max_dd": -10.0, "from_high": -5.0, "from_high_20d": -1.0, "rs": 80.0, "volume_ratio": 1.5, "deliv_ratio": 1.1,
        "turnover_cr": 200.0, "pe": 20.0, "pe_rel": 0.8, "mcap_cr": 9000.0, "change_1d": 1.0, "ret_1m": 4.0, "ret_1y": 30.0, "fno": True,
    }
    return Metric(**(base | changes))


def test_each_gate_keeps_a_stock_out_and_the_better_one_ranks_first() -> None:
    good, better = metric("GOOD"), metric("BETTER", volume_ratio=3.0, atr_pct=3.0, change_1d=-4.0, ret_1m=9.0, from_high_20d=0.0, deliv_ratio=2.0)
    out = {
        "intraday": metric("A", fno=False), "swing": metric("B", rsi=80.0), "short_term": metric("C", from_high=-30.0), "long_term": metric("D", pe=None),
    }
    banned, watched, etf = metric("E", surveillance="F&O ban"), metric("F", surveillance="GSM"), metric("G", kind="etf")
    screens.score([good, better, *out.values(), banned, watched, etf])
    assert better.intraday == 100 and better.swing == 100 and good.intraday < 100
    for screen, m in out.items():
        assert getattr(m, screen) is None, screen
    assert banned.intraday is None and watched.swing is None and watched.long_term is None and etf.swing is None


def test_percentiles_share_a_rank_when_equal() -> None:
    assert screens.percentiles([1, 2, 2, 3]) == [0, 50, 50, 100]
    assert screens.percentiles([5]) == [50]


def test_holdings_that_move_together_are_named_and_a_different_one_lowers_the_risk() -> None:
    seed("A", rising(200, 0.02))
    seed("TWIN", rising(200, 0.02))
    seed("OTHER", rising(200, 0.02, phase=1.6))
    compute.rebuild()
    p = portfolio.analyse(["A", "TWIN", "OTHER"])
    assert [(x["a"], x["b"]) for x in p["too_similar"]] == [("A", "TWIN")]
    assert p["equal"]["volatility"] < p["average_volatility"]
    assert sum(h["risk_weight"] for h in p["holdings"]) == pytest.approx(100, abs=0.2)
    with pytest.raises(NotFound, match="NOPE"):
        portfolio.analyse(["A", "NOPE"])
    seed("YOUNG", rising(20))
    with pytest.raises(Refused, match="days in common"):
        portfolio.analyse(["A", "YOUNG"])


def test_stocks_are_searched_sorted_and_paged_with_blanks_last() -> None:
    with session() as s:
        s.add_all([metric("TCS", name="Tata Consultancy", pe=None, swing=70.0), metric("TATASTEEL", name="Tata Steel", pe=9.0), metric("INFY", name="Infosys", pe=22.0, swing=90.0)])
        s.commit()
    assert [r["symbol"] for r in views.stocks(sort="pe", desc=False)["rows"]] == ["TATASTEEL", "INFY", "TCS"]
    assert {r["symbol"] for r in views.stocks(q="tata")["rows"]} == {"TCS", "TATASTEEL"}
    assert [r["symbol"] for r in views.stocks(screen="swing")["rows"]] == ["INFY", "TCS"]
    assert views.stocks(q="%")["total"] == 0  # not a wildcard
    page = views.stocks(size=2, page=9)
    assert (page["page"], page["pages"], len(page["rows"])) == (2, 2, 1)
    assert views.stocks(sort="name; drop table metric")["total"] == 3  # an unknown column is ignored


def test_the_most_traded_etf_of_each_index_is_marked() -> None:
    with session() as s:
        for sym, u, t in (("BIG", "Nifty 50", 90.0), ("SMALL", "NIFTY 50", 2.0), ("GOLD", "Gold", 5.0)):
            s.add(metric(sym, kind="etf", underlying=u, asset_class="EQUITY", turnover_cr=t))
        s.commit()
    assert {e["symbol"]: e["most_traded"] for e in views.etfs()} == {"BIG": True, "SMALL": False, "GOLD": True}


def test_what_price_and_open_interest_say_together() -> None:
    assert views.buildup(1, 5) == "long buildup" and views.buildup(-1, 5) == "short buildup"
    assert views.buildup(1, -5) == "short covering" and views.buildup(-1, -5) == "long unwinding" and views.buildup(None, 5) == ""


def test_who_is_long_index_futures_by_day_and_absent_when_nothing_is_held() -> None:
    def held(day: date, who: str, long: int, short: int) -> ParticipantDay:
        return ParticipantDay(day=day, who=who, fut_index_long=long, fut_index_short=short, fut_stock_long=0, fut_stock_short=0,
                              call_index_long=0, call_index_short=0, put_index_long=0, put_index_short=0)
    seed("UP", rising(30))
    before = LAST - timedelta(days=1)
    with session() as s:
        s.add_all([held(LAST, "FII", 1, 3), held(before, "FII", 1, 1), held(LAST, "DII", 0, 0)])
        s.commit()
    assert views.market()["participant_history"] == [{"day": before, "FII": 50.0}, {"day": LAST, "FII": 25.0, "DII": None}]


def test_a_reading_is_judged_by_what_followed_days_like_it() -> None:
    closes = [100.0 + i % 10 for i in range(60)]  # five sessions on: higher from the first half of each ten
    leans = ["bullish" if i % 10 < 5 else "bearish" for i in range(59)] + ["bullish"]
    assert insights.record(leans, closes) == {"cases": 30, "up_pct": 100, "any_pct": 55, "sessions": 5}
    assert insights.record(["mixed"] * 59 + ["bullish"], closes) is None  # too few like it
    assert insights.rank([1.0] * 30) is None and insights.rank([*range(100), 80]) == 81


def test_the_expected_range_is_what_vix_prices_in() -> None:
    day, week = insights.expected_range([100.0] * 29 + [25_000.0], [15.87] * 30)
    assert (day["points"], day["low"], day["high"]) == (250, 24_750, 25_250) and week["points"] == 559
    assert (day["cases"], day["held_pct"]) == (29, 97)


def test_the_market_page_reads_cash_only_when_both_agree() -> None:
    seed("UP", rising(30))
    compute.rebuild()

    def cash(fii: float, dii: float) -> dict:
        with session() as s:
            for who, net in (("FII", fii), ("DII", dii)):
                s.merge(CashFlow(day=LAST, who=who, buy_cr=0, sell_cr=0, net_cr=net))
            s.commit()
        return next(i for i in views.market()["insights"] if i["key"] == "cash")
    assert [cash(5, 6)["lean"], cash(-5, -6)["lean"], cash(-5, 6)["lean"]] == ["bullish", "bearish", "mixed"]
    assert cash(-5, 6)["reading"].startswith("FIIs sold ₹5.0 cr net and DIIs bought ₹6.0 cr net")


def test_the_market_page_and_the_report_work_with_no_data_and_with_a_little() -> None:
    assert views.market() == {"day": None} and views.tape() == [] and compute.rebuild() == "no market data yet"
    seed("UP", rising(30))
    compute.rebuild()
    assert views.market()["breadth"]["stocks"] == 1
    assert "nothing passed" in report.build()


def test_a_sectors_phase_and_a_stocks_trend() -> None:
    up, down = [1 + i / 100 for i in range(70)], [2 - i / 100 for i in range(70)]
    assert insights.phase(up) == "leading" and insights.phase(down) == "lagging" and insights.phase(up[:63]) is None
    assert insights.phase([1.0] * 40 + [3.0] * 20 + [2.0] * 10) == "weakening" and insights.phase([3.0] * 40 + [1.0] * 20 + [2.0] * 10) == "improving"
    assert [insights.trend(*x) for x in ((3, 2, 1), (1, 2, 1), (3, 1, 2), (1, 2, 3), (1, 2, None))] == ["uptrend", "pullback", "recovering", "downtrend", None]


def test_a_sector_is_read_against_the_nifty_with_its_stocks() -> None:
    closes = rising()
    seed("STEEL", closes, industry="Metals")
    seed("YOUNG", closes[-30:])
    with session() as s:
        for i, c in enumerate(closes):
            day = LAST - timedelta(days=len(closes) - 1 - i)
            s.add_all([IndexDay(name="Nifty Metal", day=day, close=c), IndexDay(name="Nifty 50", day=day, close=100 + i % 3 / 10)])
        s.add_all([IndexMember(index_name="Nifty Metal", symbol=x) for x in ("STEEL", "YOUNG", "UNTRADED")])
        s.add_all([IndexDay(name="Nifty Alpha 50", day=LAST, close=5), IndexMember(index_name="Nifty Alpha 50", symbol="STEEL")])
        s.add_all([PreOpen(symbol="STEEL", day=LAST, price=1, change_pct=2, qty=1, turnover_cr=0.2), PreOpen(symbol="YOUNG", day=LAST, price=1, change_pct=-9, qty=1, turnover_cr=0.01)])
        s.commit()
    compute.rebuild()
    (row,) = views.sectors()["rows"]
    assert (row["phase"], row["lean"], row["stocks"], row["measured"], row["above_50d"]) == ("leading", "bullish", 2, 1, 1)
    assert row["record"]["up_pct"] >= 50
    members = {m["symbol"]: m for m in views.sector("Nifty Metal")["members"]}
    assert members["STEEL"]["sector_beta"] == pytest.approx(1) and members["STEEL"]["vs_sector"] == pytest.approx(0, abs=0.01)
    assert members["YOUNG"]["trend"] is None and members["YOUNG"]["sector_beta"] is None
    stock = views.security("STEEL")
    assert stock["strategies"] == ["Nifty Alpha 50"] and [r["name"] for r in views.sectors(datasets.STRATEGY_FILES)["rows"]] == ["Nifty Alpha 50"]
    assert views.sector("Nifty Alpha 50")["phase"] is None  # one day of history says nothing
    assert [x["name"] for x in stock["sectors"]] == ["Nifty Metal"] and stock["insights"][0]["lean"] == "bullish" and stock["pre_open"]["change_pct"] == 2
    with session() as s:
        s.add_all([metric("BOUGHT", volume_ratio=4.0), metric("SOLD", volume_ratio=3.0, change_1d=-2.0), metric("CALM", volume_ratio=1.2)])
        s.commit()
    page = views.market()
    assert ([x["symbol"] for x in page["active_up"]], [x["symbol"] for x in page["active_down"]]) == (["BOUGHT"], ["SOLD"])
    auction = page["pre_open"]
    assert (auction["up"], auction["down"], [x["symbol"] for x in auction["gainers"]], auction["losers"]) == (1, 1, ["STEEL"], [])
    with pytest.raises(NotFound):
        views.sector("Nifty Nonsense")


def test_an_etfs_premium_is_against_the_nav_of_the_same_day() -> None:
    before = LAST - timedelta(days=1)
    seed("NIFTYBEES", [*rising(28), 102, 150], kind="etf")
    compute.rebuild()
    with session() as s:
        s.add(EtfNav(symbol="NIFTYBEES", day=before, nav=100))
        s.commit()
    (e,) = views.etfs()
    assert (e["premium"], e["nav_day"]) == (2, before)


def test_the_heatmap_holds_the_stocks_with_a_sector_largest_first() -> None:
    with session() as s:
        s.add_all([metric("SMALL", industry="Power", mcap_cr=10.0), metric("BIG", industry="Power", mcap_cr=99.0), metric("NONE"), metric("FUND", kind="etf", industry="Power")])
        s.commit()
    assert [r["symbol"] for r in views.heatmap()] == ["BIG", "SMALL"]
