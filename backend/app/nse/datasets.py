"""Every report taken from NSE: where it is, how it is read, and the table it fills.

A reader takes the file's bytes and the day asked for and returns rows. It checks the date written
INSIDE the file: on a holiday NSE answers 200 with the last session's data under the holiday's name.
A column that is missing raises (KeyError), so a changed format is an error, never silent zeros.
"""

from __future__ import annotations

import csv
import io
import json
import zipfile
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlmodel import Session, SQLModel, col, delete, insert, select, update

from app.core.models import (
    BoardMeeting,
    CalendarDay,
    CashFlow,
    CorporateAction,
    Deal,
    EquityDay,
    EtfNav,
    FnoDay,
    IndexDay,
    IndexMember,
    ParticipantDay,
    PreOpen,
    Security,
    ShortSale,
)
from app.market.calendar import today
from app.nse.client import ARCHIVES, SITE, NotPublished
from app.options.pricing import implied_vol, intrinsic

# A security trades in one of these at a time; the rest are bonds, gold bonds and rights.
SERIES = {"EQ", "BE", "BZ", "SM", "ST"}
Rows = list[dict[str, Any]]


# -- reading ----------------------------------------------------------------------------------------


def text(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252")


def unzip(raw: bytes, prefix: str = "") -> bytes:
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        return z.read(next(n for n in z.namelist() if n.startswith(prefix)))


def table(raw: bytes, skip: int = 0) -> list[dict[str, str]]:
    """A CSV as dicts, names and values stripped; `skip` title lines come before the header."""
    lines = list(csv.reader(io.StringIO(text(raw))))[skip:]
    head = [h.strip() for h in lines[0]]
    return [dict(zip(head, (v.strip() for v in row), strict=False)) for row in lines[1:] if any(v.strip() for v in row)]


def number(v: str) -> float | None:
    v = v.replace(",", "").strip()
    return None if v in ("", "-", "NA") else float(v)


def need(v: str) -> float:
    out = number(v)
    if out is None:
        raise ValueError("a number is missing")
    return out


def parse_day(v: str, fmt: str = "%d-%b-%Y") -> date:
    return datetime.strptime(v.strip().title(), fmt).date()  # noqa: DTZ007 - a calendar date


def check_day(found: date, asked: date) -> None:
    if found != asked:
        raise NotPublished(f"asked for {asked}, the file is {found}")


# -- one reader per report ----------------------------------------------------------------------------


def prices(raw: bytes, day: date) -> Rows:
    rows = table(raw)
    check_day(parse_day(rows[0]["DATE1"]), day)
    return [
        {
            "symbol": r["SYMBOL"], "day": day, "series": r["SERIES"], "prev_close": need(r["PREV_CLOSE"]),
            "open": need(r["OPEN_PRICE"]), "high": need(r["HIGH_PRICE"]), "low": need(r["LOW_PRICE"]), "close": need(r["CLOSE_PRICE"]),
            "volume": int(need(r["TTL_TRD_QNTY"])), "turnover_cr": need(r["TURNOVER_LACS"]) / 100,
            "trades": int(need(r["NO_OF_TRADES"])), "deliv_pct": number(r["DELIV_PER"]), "adj_prev_close": None,
        }
        for r in rows if r["SERIES"] in SERIES
    ]


def adjusted_closes(raw: bytes, day: date) -> Rows:
    rows = table(raw)
    check_day(parse_day(rows[0]["Date"]), day)
    out = []
    for r in rows:
        prev = number(r["Underlying Previous Day Close Price (B)"])
        if prev:
            out.append({"symbol": r["Symbol"], "day": day, "adj_prev_close": prev})
    return out


def indices(raw: bytes, day: date) -> Rows:
    rows = table(raw)
    check_day(parse_day(rows[0]["Index Date"], "%d-%m-%Y"), day)
    out = []
    for r in rows:
        close = number(r["Closing Index Value"])
        if close is None:
            continue
        out.append({
            "name": r["Index Name"], "day": day, "open": number(r["Open Index Value"]), "high": number(r["High Index Value"]),
            "low": number(r["Low Index Value"]), "close": close, "change_pct": number(r["Change(%)"]),
            "pe": number(r["P/E"]), "pb": number(r["P/B"]), "div_yield": number(r["Div Yield"]),
        })
    return out


def participants(raw: bytes, day: date) -> Rows:
    title = text(raw).splitlines()[0]
    check_day(parse_day(title.split("as on")[1].strip(' ",'), "%b %d, %Y"), day)
    return [
        {
            "day": day, "who": r["Client Type"],
            "fut_index_long": int(need(r["Future Index Long"])), "fut_index_short": int(need(r["Future Index Short"])),
            "fut_stock_long": int(need(r["Future Stock Long"])), "fut_stock_short": int(need(r["Future Stock Short"])),
            "call_index_long": int(need(r["Option Index Call Long"])), "call_index_short": int(need(r["Option Index Call Short"])),
            "put_index_long": int(need(r["Option Index Put Long"])), "put_index_short": int(need(r["Option Index Put Short"])),
        }
        for r in table(raw, skip=1) if r["Client Type"] != "TOTAL"
    ]


@dataclass(frozen=True)
class Contract:
    kind: str  # call | put | future
    expiry: date
    strike: float
    close: float
    prev_close: float
    oi: int
    oi_change: int
    volume: int  # contracts


def contracts(raw: bytes, day: date) -> dict[str, tuple[float, int, list[Contract]]]:
    """Every contract of the day's F&O bhavcopy: symbol -> (spot, lot, contracts)."""
    rows = csv.DictReader(io.StringIO(text(unzip(raw))))
    out: dict[str, tuple[float, int, list[Contract]]] = {}
    checked = False
    for r in rows:
        if not checked:
            check_day(date.fromisoformat(r["TradDt"]), day)
            checked = True
        kind = {"CE": "call", "PE": "put"}.get(r["OptnTp"], "future")
        entry = out.setdefault(r["TckrSymb"], (need(r["UndrlygPric"]), int(r["NewBrdLotQty"]), []))
        entry[2].append(Contract(
            kind, date.fromisoformat(r["XpryDt"]), number(r["StrkPric"]) or 0.0, need(r["ClsPric"]), need(r["PrvsClsgPric"]),
            int(r["OpnIntrst"]), int(r["ChngInOpnIntrst"]), int(r["TtlTradgVol"]),
        ))
    return out


def max_pain(options: list[Contract]) -> float | None:
    """The settlement price at which option buyers, together, are paid least."""
    live = [c for c in options if c.oi]
    if not live:
        return None
    return min(sorted({c.strike for c in live}), key=lambda s: sum(intrinsic(c.kind, c.strike, s) * c.oi for c in live))


def atm_iv(options: list[Contract], spot: float, day: date) -> float | None:
    """The IV, in %, at the strike nearest the spot where both sides traded. The forward comes from
    put-call parity there, so neither a rate nor a dividend has to be assumed."""
    sides: dict[float, dict[str, Contract]] = defaultdict(dict)
    for c in options:
        if c.volume and c.close:
            sides[c.strike][c.kind] = c
    both = [k for k, v in sides.items() if len(v) == 2]
    if not both:
        return None
    strike = min(both, key=lambda k: abs(k - spot))
    if abs(strike / spot - 1) > 0.05:
        return None
    call, put = sides[strike]["call"], sides[strike]["put"]
    iv = implied_vol("call", strike + call.close - put.close, strike, call.close, 24.0 * (call.expiry - day).days)
    return None if iv is None else round(100 * iv, 2)


def fno(raw: bytes, day: date) -> Rows:
    out = []
    for symbol, (spot, lot, rows) in contracts(raw, day).items():
        futures = sorted((c for c in rows if c.kind == "future"), key=lambda c: c.expiry)
        options = [c for c in rows if c.kind != "future"]
        near = next((f for f in futures if f.expiry > day), None)
        fut_oi, fut_change = sum(f.oi for f in futures), sum(f.oi_change for f in futures)
        calls, puts = (sum(c.oi for c in options if c.kind == k) for k in ("call", "put"))
        expiry = min((c.expiry for c in options if c.expiry > day), default=None)
        nearest = [c for c in options if c.expiry == expiry]
        out.append({
            "symbol": symbol, "day": day, "spot": spot, "lot": lot,
            "fut_close": near.close if near else None,
            "fut_change_pct": round(100 * (near.close / near.prev_close - 1), 2) if near and near.prev_close else None,
            "fut_oi": fut_oi, "fut_oi_change_pct": round(100 * fut_change / (fut_oi - fut_change), 2) if fut_oi > fut_change else None,
            "call_oi": calls, "put_oi": puts, "pcr": round(puts / calls, 3) if calls else None,
            "expiry": expiry, "max_pain": max_pain(nearest), "atm_iv": atm_iv(nearest, spot, day),
        })
    return out


def valuations(raw: bytes, day: date) -> Rows:
    return [{"symbol": r["SYMBOL"], "pe": number(r["ADJUSTED P/E"])} for r in table(raw)]


def market_caps(raw: bytes, day: date) -> Rows:
    rows = table(unzip(raw, "mcap"))
    check_day(parse_day(rows[0]["Trade Date"], "%d %b %Y"), day)
    return [{"symbol": r["Symbol"], "mcap_cr": round((number(r["Market Cap(Rs.)"]) or 0) / 1e7, 2)} for r in rows if r["Series"] in SERIES]


SURVEILLANCE = {
    "GSM": "GSM", "Long_Term_Additional_Surveillance_Measure (Long Term ASM)": "ASM long term",
    "Short_Term_Additional_Surveillance_Measure (Short Term ASM)": "ASM short term",
    "Insolvency_Resolution_Process(IRP)": "Insolvency", "Default": "Default", "ESM": "ESM",
}


def surveillance(raw: bytes, day: date) -> Rows:
    # The file writes 100 for "not on this list" and a stage number for "on it".
    return [
        {"symbol": r["Symbol"], "surveillance": ", ".join(name for column, name in SURVEILLANCE.items() if r[column] not in ("100", ""))}
        for r in table(raw)
    ]


def fno_bans(raw: bytes, day: date) -> Rows:
    lines = text(raw).splitlines()
    check_day(parse_day(lines[0].split("Trade Date")[1].strip(" :")), day)
    return [{"symbol": line.split(",")[1].strip(), "fno_ban": True} for line in lines[1:] if "," in line]


def stock_list(raw: bytes, day: date) -> Rows:
    return [{"symbol": r["SYMBOL"], "name": r["NAME OF COMPANY"], "kind": "stock", "isin": r["ISIN NUMBER"]} for r in table(raw)]


def sme_list(raw: bytes, day: date) -> Rows:
    return [{"symbol": r["SYMBOL"], "name": r["NAME_OF_COMPANY"], "kind": "sme", "isin": r["ISIN_NUMBER"]} for r in table(raw)]


def etf_list(raw: bytes, day: date) -> Rows:
    return [
        {"symbol": r["Symbol"], "name": r["SecurityName"], "kind": "etf", "isin": r["ISINNumber"],
         "underlying": r["Underlying Key"] or r["Underlying Asset"], "asset_class": r["ETF Underlying"].upper()}
        for r in table(raw)
    ]


def industries(raw: bytes, day: date) -> Rows:
    return [{"symbol": r["Symbol"], "industry": r["Industry"]} for r in table(raw)]


def deals(kind: str) -> Callable[[bytes, date], Rows]:
    def read(raw: bytes, day: date) -> Rows:
        return [
            {"day": parse_day(r["Date"]), "kind": kind, "idx": i, "symbol": r["Symbol"], "client": r["Client Name"],
             "side": r["Buy/Sell"].lower(), "qty": int(need(r["Quantity Traded"])), "price": need(r["Trade Price / Wght. Avg. Price"])}
            for i, r in enumerate(table(raw)) if r["Date"].upper() != "NO RECORDS"
        ]
    return read


def cash_flows(raw: bytes, day: date) -> Rows:
    return [
        {"day": parse_day(r["date"]), "who": "FII" if r["category"].startswith("FII") else "DII",
         "buy_cr": float(r["buyValue"]), "sell_cr": float(r["sellValue"]), "net_cr": float(r["netValue"])}
        for r in json.loads(raw)
    ]


def corporate_actions(raw: bytes, day: date) -> Rows:
    return [{"symbol": r["symbol"], "ex_date": parse_day(r["exDate"]), "subject": r["subject"].strip()} for r in json.loads(raw) if r["exDate"] != "-"]


def board_meetings(raw: bytes, day: date) -> Rows:
    return [{"symbol": r["symbol"], "day": parse_day(r["date"]), "purpose": r["purpose"]} for r in json.loads(raw)]


def holidays(raw: bytes, day: date) -> Rows:
    """The cash market's; the file has other markets' too. NSE stars the day it holds a Muhurat session on."""
    return [
        {"day": parse_day(r["tradingDate"]), "name": r["description"].strip(" *"), "kind": "special" if "*" in r["description"] else "closed"}
        for r in json.loads(raw)["CM"]
    ]


def pre_open(raw: bytes, day: date) -> Rows:
    file = json.loads(raw)
    held = parse_day(file["timestamp"].split()[0])  # the last auction's, whatever the day asked for
    return [
        {"symbol": r["symbol"], "day": held, "price": r["iep"], "change_pct": r["pChange"], "qty": r["finalQuantity"], "turnover_cr": r["totalTurnover"] / 1e7}
        for r in (x["metadata"] for x in file["data"]) if r["series"] in SERIES and r["iep"]
    ]


def etf_navs(raw: bytes, day: date) -> Rows:
    file = json.loads(raw)
    navs = ((r["symbol"], number(r["nav"] or "")) for r in file["data"])  # null for an ETF its fund house gave none for
    return [{"symbol": symbol, "day": parse_day(file["navDate"]), "nav": nav} for symbol, nav in navs if nav]


def short_sales(raw: bytes, day: date) -> Rows:
    return [{"symbol": r["symbol"], "day": parse_day(r["date"]), "qty": int(need(r["qty"]))} for r in json.loads(raw)["SHORT_DEALS_DATA"]]


def members(index: str) -> Callable[[bytes, date], Rows]:
    return lambda raw, day: [{"index_name": index, "symbol": r["Symbol"]} for r in table(raw)]


# -- storing --------------------------------------------------------------------------------------------


def replace_into(model: type[SQLModel]) -> Callable[[Session, Rows], None]:
    def store(s: Session, rows: Rows) -> None:
        s.exec(insert(model).prefix_with("OR REPLACE"), params=rows)  # type: ignore[call-overload]
    return store


def store_deals(s: Session, rows: Rows) -> None:
    for day in {r["day"] for r in rows}:  # an evening file may list more than the afternoon's, in another order
        s.exec(delete(Deal).where(Deal.day == day, Deal.kind == rows[0]["kind"]))  # type: ignore[arg-type]
    replace_into(Deal)(s, rows)


def store_meetings(s: Session, rows: Rows) -> None:
    s.exec(delete(BoardMeeting).where(col(BoardMeeting.day) > today()))  # one that was moved is listed under its new day only
    replace_into(BoardMeeting)(s, rows)


def store_holidays(s: Session, rows: Rows) -> None:
    """NSE's list as it is now (it moves Eid, for one), leaving what the owner entered."""
    listed = {r["day"]: r for r in rows}
    years = {d.year for d in listed}
    for have in s.exec(select(CalendarDay)).all():
        if new := listed.pop(have.day, None):
            have.nse = True
            if not have.by_hand:
                have.name, have.kind = new["name"], new["kind"]
        elif have.nse and have.day > today() and have.day.year in years:
            have.nse = False
            if not have.by_hand:
                s.delete(have)
    s.add_all(CalendarDay(**r, nse=True) for r in listed.values())


def store_members(s: Session, rows: Rows) -> None:
    s.exec(delete(IndexMember).where(IndexMember.index_name == rows[0]["index_name"]))  # type: ignore[arg-type]
    replace_into(IndexMember)(s, rows)


def store_adjusted(s: Session, rows: Rows) -> None:
    by_symbol = {r["symbol"]: r["adj_prev_close"] for r in rows}
    s.connection().exec_driver_sql(
        "UPDATE equityday SET adj_prev_close = ? WHERE symbol = ? AND day = ?",
        [(v, k, rows[0]["day"].isoformat()) for k, v in by_symbol.items()],
    )


def securities(reset: dict[str, Any] | None = None) -> Callable[[Session, Rows], None]:
    """Fill some of `Security`'s columns and leave the others. `reset` clears a flag the file only lists
    the holders of."""
    def store(s: Session, rows: Rows) -> None:
        if reset:
            s.exec(update(Security).values(**reset))
        for r in rows:
            row = s.get(Security, r["symbol"])
            if row is None:
                if "kind" not in r:
                    continue  # only the listings say what exists
                row = Security(symbol=r["symbol"])
            for k, v in r.items():
                setattr(row, k, v)
            s.add(row)
    return store


# -- the catalogue ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Dataset:
    name: str
    label: str
    url: Callable[[date], str]
    read: Callable[[bytes, date], Rows]
    store: Callable[[Session, Rows], None]
    ext: str = "csv"
    empty_ok: bool = False
    since: date = date(2020, 1, 1)


def _archive(path: str) -> Callable[[date], str]:
    return lambda d: f"{ARCHIVES}/{d.strftime(path)}"


def _actions(index: str) -> Callable[[date], str]:
    def url(d: date) -> str:
        start, end = d - timedelta(days=420), d + timedelta(days=60)
        return f"{SITE}/api/corporates-corporateActions?index={index}&from_date={start:%d-%m-%Y}&to_date={end:%d-%m-%Y}"
    return url


# Each sector index and the end of its member list's file name, spelled as NSE spells it.
SECTOR_FILES = {
    "Nifty Auto": "niftyautolist", "Nifty Bank": "niftybanklist", "Nifty Cement": "niftyCement_list", "Nifty Chemicals": "niftyChemicals_list",
    "Nifty Consumer Durables": "niftyconsumerdurableslist", "Nifty Energy": "niftyenergylist", "Nifty Financial Services": "niftyfinancelist",
    "Nifty Financial Services Ex-Bank": "niftyfinancialservicesexbank_list", "Nifty FMCG": "niftyfmcglist", "Nifty Healthcare Index": "niftyhealthcarelist",
    "Nifty IT": "niftyitlist", "Nifty Media": "niftymedialist", "Nifty Metal": "niftymetallist", "Nifty Oil & Gas": "niftyoilgaslist",
    "Nifty Pharma": "niftypharmalist", "Nifty Private Bank": "nifty_privatebanklist", "Nifty PSU Bank": "niftypsubanklist", "Nifty Realty": "niftyrealtylist",
    "Nifty REITs & Realty": "niftyREITsRealty_list", "Nifty500 Healthcare": "nifty500Healthcare_list",
    "Nifty MidSmall Financial Services": "niftymidsmallfinancailservice_list", "Nifty MidSmall Healthcare": "niftymidsmallhealthcare_list",
    "Nifty MidSmall IT & Telecom": "niftymidsmallitAndtelecom_list",
}
# Indices that pick stocks by a rule: what style the market is paying for. None: the index is shown without
# its stocks, as no list was found, or (Momentum 30) the file under its name holds 50.
STRATEGY_FILES = {
    "Nifty200 Momentum 30": None, "Nifty Midcap150 Momentum 50": "niftymidcap150momentum50_list", "Nifty500 Momentum 50": "nifty500Momentum50_list",
    "NIFTY100 Quality 30": "nifty100Quality30list", "NIFTY200 Quality 30": "nifty200Quality30_list", "NIFTY Midcap150 Quality 50": "niftymidcap150quality50list",
    "Nifty Smallcap250 Quality 50": "niftySmallcap250_Quality50_list", "Nifty500 Quality 50": "nifty500Quality50_list",
    "Nifty50 Value 20": "Nifty50_Value20", "Nifty200 Value 30": "nifty200Value30_list", "NIFTY500 Value 50": "nifty500Value50_list",
    "Nifty Alpha 50": "nifty_Alpha_Index", "NIFTY100 Alpha 30": "nifty100Alpha30list", "Nifty200 Alpha 30": "nifty200alpha30_list",
    "Nifty Low Volatility 50": None, "Nifty100 Low Volatility 30": "Nifty100LowVolatility30list", "Nifty500 Low Volatility 50": "nifty500LowVolatility50_list",
    "NIFTY Alpha Low-Volatility 30": "nifty_alpha_lowvol30list", "Nifty High Beta 50": None, "Nifty Dividend Opportunities 50": "niftydivopp50list",
    "Nifty Growth Sectors 15": "NiftyGrowth_Sectors15_Index", "Nifty500 Multicap Momentum Quality 50": "nifty500MulticapMomentumQuality50_list",
    "Nifty Smallcap250 Momentum Quality 100": "niftySmallcap250MomentumQuality100_list",
    "Nifty MidSmallcap400 Momentum Quality 100": "niftyMidSmallcap400MomentumQuality100_list", "Nifty500 Multifactor MQVLv 50": "nifty500MultifactorMQVLv50_list",
}
# Also fetched on its own at 09:12: by the evening the market has long opened.
PRE_OPEN = Dataset("pre_open", "Prices matched before the market opens", lambda d: f"{SITE}/api/market-data-pre-open?key=ALL", pre_open, replace_into(PreOpen), "json")

# One file per trading day, kept as history. `prices` is first: it says whether the day was one.
DAILY = [
    Dataset("prices", "Prices and delivery, every stock and ETF", _archive("products/content/sec_bhavdata_full_%d%m%Y.csv"), prices, replace_into(EquityDay)),
    Dataset("adjusted_closes", "Previous closes adjusted for splits and bonuses", _archive("archives/nsccl/volt/CMVOLT_%d%m%Y.CSV"), adjusted_closes, store_adjusted),
    Dataset("indices", "Every index, with P/E, P/B and yield", _archive("content/indices/ind_close_all_%d%m%Y.csv"), indices, replace_into(IndexDay)),
    Dataset("fno", "Every futures and options contract", _archive("content/fo/BhavCopy_NSE_FO_0_0_0_%Y%m%d_F_0000.csv.zip"), fno, replace_into(FnoDay), "zip", since=date(2024, 7, 8)),
    Dataset("participants", "Derivative positions of FIIs, DIIs, clients and pros", _archive("content/nsccl/fao_participant_oi_%d%m%Y.csv"), participants, replace_into(ParticipantDay)),
]
# Lists that are only ever current. The listings are first: the others fill columns of the same rows.
LATEST = [
    Dataset("stock_list", "Listed companies", _archive("content/equities/EQUITY_L.csv"), stock_list, securities()),
    Dataset("sme_list", "Listed SME companies", _archive("emerge/corporates/content/SME_EQUITY_L.csv"), sme_list, securities()),
    Dataset("etf_list", "Listed ETFs", _archive("content/equities/eq_etfseclist.csv"), etf_list, securities()),
    Dataset("industries", "Industries of the 750 largest companies", _archive("content/indices/ind_niftytotalmarket_list.csv"), industries, securities()),
    Dataset("corporate_actions", "Splits, bonuses, dividends and rights", _actions("equities"), corporate_actions, replace_into(CorporateAction), "json"),
    Dataset("sme_actions", "SME splits, bonuses and dividends", _actions("sme"), corporate_actions, replace_into(CorporateAction), "json", empty_ok=True),
    Dataset("etf_actions", "ETF splits", _actions("mf"), corporate_actions, replace_into(CorporateAction), "json", empty_ok=True),
    Dataset("board_meetings", "Results and board meetings ahead", lambda d: f"{SITE}/api/event-calendar", board_meetings, store_meetings, "json", empty_ok=True),
    Dataset("holidays", "Trading holidays", lambda d: f"{SITE}/api/holiday-master?type=trading", holidays, store_holidays, "json"),
    Dataset("cash_flows", "FII and DII buying and selling in cash", lambda d: f"{SITE}/api/fiidiiTradeReact", cash_flows, replace_into(CashFlow), "json"),
    Dataset("bulk_deals", "Bulk deals", _archive("content/equities/bulk.csv"), deals("bulk"), store_deals, empty_ok=True),
    Dataset("block_deals", "Block deals", _archive("content/equities/block.csv"), deals("block"), store_deals, empty_ok=True),
    Dataset("short_sales", "Shares sold short", lambda d: f"{SITE}/api/snapshot-capital-market-largedeal", short_sales, replace_into(ShortSale), "json", empty_ok=True),
    Dataset("etf_navs", "Net asset value of every ETF", lambda d: f"{SITE}/api/etf", etf_navs, replace_into(EtfNav), "json"),
    PRE_OPEN,
]
# Files of which only the last trading day's matters, asked for once for each.
LAST_DAY = [
    Dataset("valuations", "P/E ratios", _archive("content/equities/peDetail/PE_%d%m%y.csv"), valuations, securities({"pe": None})),
    Dataset("market_caps", "Market capitalisation", _archive("archives/equities/bhavcopy/pr/PR%d%m%y.zip"), market_caps, securities(), "zip"),
    Dataset("surveillance", "Exchange surveillance lists", _archive("content/cm/REG1_IND%d%m%y.csv"), surveillance, securities({"surveillance": ""})),
    Dataset("fno_bans", "Stocks in the F&O ban", _archive("archives/fo/sec_ban/fo_secban_%d%m%Y.csv"), fno_bans, securities({"fno_ban": False}), empty_ok=True),
    Dataset("members_nifty500list", "Stocks in Nifty 500", _archive("content/indices/ind_nifty500list.csv"), members("Nifty 500"), store_members),
    *(Dataset(f"members_{file}", f"Stocks in {name}", _archive(f"content/indices/ind_{file}.csv"), members(name), store_members) for name, file in (SECTOR_FILES | STRATEGY_FILES).items() if file),
]
ALL: Iterable[Dataset] = (*DAILY, *LATEST, *LAST_DAY)
