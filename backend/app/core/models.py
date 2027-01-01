"""Database tables. SQLite through SQLModel. The Celery worker writes market data and research; the
API writes settings, sessions, read marks and holdings. Both write what the broker says."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import JSON, Column, LargeBinary
from sqlmodel import Field, SQLModel


class KV(SQLModel, table=True):
    """Runtime settings and secrets the process generates for itself (the session key)."""

    key: str = Field(primary_key=True)
    value: Any = Field(sa_column=Column(JSON))


class EventLog(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    ts: float = Field(index=True)
    type: str = Field(index=True)
    level: str  # info | warning | error
    message: str
    data: Any = Field(default=None, sa_column=Column(JSON))
    read_at: float | None = None  # when it was read as a notification


class JobRun(SQLModel, table=True):
    """One run of a Celery job."""

    id: int | None = Field(default=None, primary_key=True)
    job: str = Field(index=True)
    started_at: float = Field(index=True)
    ms: float | None = None  # None: still running, or the worker died in it
    result: str = ""
    error: str = ""


# -- what NSE published ---------------------------------------------------------------------------


class Fetch(SQLModel, table=True):
    """The state of one dataset on one day. `ok` is never fetched again; `closed` was no trading day."""

    dataset: str = Field(primary_key=True)
    day: date = Field(primary_key=True)
    status: str  # ok | waiting | closed | error
    rows: int = 0
    at: float
    error: str = ""


class Security(SQLModel, table=True):
    symbol: str = Field(primary_key=True)
    name: str = ""
    kind: str = "stock"  # stock | sme | etf
    isin: str = ""
    industry: str = ""  # NSE's, for the 750 stocks of the Total Market index
    underlying: str = ""  # an ETF's index or commodity
    asset_class: str = ""  # an ETF's: EQUITY | COMMODITY | DEBT | GLOBAL INDICES | HYBRID
    pe: float | None = None
    mcap_cr: float | None = None
    surveillance: str = ""  # GSM, ASM, IRP...: the exchange's own warning
    fno_ban: bool = False


class EquityDay(SQLModel, table=True):
    """One stock or ETF on one day, exactly as traded: prices are adjusted when read (`research.prices`)."""

    symbol: str = Field(primary_key=True)
    day: date = Field(primary_key=True, index=True)
    series: str
    prev_close: float
    open: float
    high: float
    low: float
    close: float
    volume: int
    turnover_cr: float
    trades: int = 0
    deliv_pct: float | None = None
    adj_prev_close: float | None = None  # NSE's previous close restated for a split or bonus effective today


class IndexDay(SQLModel, table=True):
    name: str = Field(primary_key=True)
    day: date = Field(primary_key=True, index=True)
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float
    change_pct: float | None = None
    pe: float | None = None
    pb: float | None = None
    div_yield: float | None = None


class IndexMember(SQLModel, table=True):
    """The stocks in each sector and strategy index now; NSE publishes no past lists."""

    index_name: str = Field(primary_key=True)
    symbol: str = Field(primary_key=True, index=True)


class PreOpen(SQLModel, table=True):
    """What the 09:00 auction matched, before the market opened."""

    symbol: str = Field(primary_key=True)
    day: date = Field(primary_key=True, index=True)
    price: float
    change_pct: float  # against the previous close
    qty: int
    turnover_cr: float


class EtfNav(SQLModel, table=True):
    """What one unit of an ETF was worth, by its fund house. Published a day late."""

    symbol: str = Field(primary_key=True)
    day: date = Field(primary_key=True, index=True)
    nav: float


class ShortSale(SQLModel, table=True):
    """Shares sold short, as brokers reported them. Published a day late."""

    symbol: str = Field(primary_key=True)
    day: date = Field(primary_key=True)
    qty: int


class FnoDay(SQLModel, table=True):
    """One underlying's futures and options on one day; the full contract list stays in the raw file."""

    symbol: str = Field(primary_key=True)
    day: date = Field(primary_key=True, index=True)
    spot: float
    lot: int
    fut_close: float | None = None  # the nearest future
    fut_change_pct: float | None = None
    fut_oi: int = 0  # every expiry, in shares
    fut_oi_change_pct: float | None = None
    call_oi: int = 0
    put_oi: int = 0
    pcr: float | None = None
    expiry: date | None = None  # the nearest option expiry after `day`: max pain and IV are its
    max_pain: float | None = None
    atm_iv: float | None = None  # % a year


class ParticipantDay(SQLModel, table=True):
    """Open derivative contracts by who holds them."""

    day: date = Field(primary_key=True)
    who: str = Field(primary_key=True)  # Client | DII | FII | Pro
    fut_index_long: int
    fut_index_short: int
    fut_stock_long: int
    fut_stock_short: int
    call_index_long: int
    call_index_short: int
    put_index_long: int
    put_index_short: int


class CashFlow(SQLModel, table=True):
    """What FIIs and DIIs bought and sold in cash, in crore rupees."""

    day: date = Field(primary_key=True)
    who: str = Field(primary_key=True)  # FII | DII
    buy_cr: float
    sell_cr: float
    net_cr: float


class Deal(SQLModel, table=True):
    """A bulk or block deal. The row number tells apart two identical deals of one day."""

    day: date = Field(primary_key=True)
    kind: str = Field(primary_key=True)  # bulk | block
    idx: int = Field(primary_key=True)
    symbol: str = Field(index=True)
    client: str
    side: str  # buy | sell
    qty: int
    price: float


class CorporateAction(SQLModel, table=True):
    symbol: str = Field(primary_key=True)
    ex_date: date = Field(primary_key=True)
    subject: str = Field(primary_key=True)


class BoardMeeting(SQLModel, table=True):
    symbol: str = Field(primary_key=True)
    day: date = Field(primary_key=True)
    purpose: str = Field(primary_key=True)


class CalendarDay(SQLModel, table=True):
    """A day that is not what its weekday says: NSE's holidays, and what the owner entered."""

    day: date = Field(primary_key=True)
    name: str
    kind: str  # closed | special (a short session, as at Diwali) | full (trading on a weekend, say)
    opens: str | None = None  # a special session's times, "18:00"; None until NSE says
    closes: str | None = None
    nse: bool = False  # NSE lists it
    by_hand: bool = False  # the owner changed it: NSE's list no longer does


# -- the owner's own money ------------------------------------------------------------------------


class Deposit(SQLModel, table=True):
    """Money put in, or taken out when negative, and what each bucket got of it. The rest is cash."""

    id: int | None = Field(default=None, primary_key=True)
    day: date
    amount: float
    split: Any = Field(sa_column=Column(JSON))  # bucket -> rupees


class Holding(SQLModel, table=True):
    """One position, entered by hand. Kept as it was dealt: a later split is applied when read."""

    id: int | None = Field(default=None, primary_key=True)
    bucket: str = Field(index=True)
    kind: str  # share | future | call | put
    symbol: str
    expiry: date | None = None
    strike: float | None = None
    side: str  # buy | sell
    qty: float  # shares, or lots times the lot size
    price: float
    day: date
    stop: float | None = None
    target: float | None = None
    margin: float | None = None  # money the broker holds, when it is not qty times price
    exit_price: float | None = None
    exit_day: date | None = None
    charges: float = 0


# -- what the broker says -------------------------------------------------------------------------


class BrokerOrder(SQLModel, table=True):
    id: str = Field(primary_key=True)
    exchange_id: str = Field("", index=True)
    at: float = Field(index=True)
    symbol: str
    side: str  # buy | sell
    qty: float
    filled: float
    status: str = Field(index=True)  # filled | cancelled | rejected | pending | transit | expired
    type: str = ""
    product: str = ""
    limit_price: float | None = None
    stop_price: float | None = None
    price: float | None = None  # the average it filled at
    tag: str = ""
    message: str = ""


class BrokerTrade(SQLModel, table=True):
    """One fill, as the exchange made it."""

    id: str = Field(primary_key=True)
    at: float = Field(index=True)
    order_id: str
    symbol: str
    side: str
    qty: float
    price: float
    value: float
    segment: int
    product: str = ""
    tag: str = ""


class BrokerCharge(SQLModel, table=True):
    """Everything paid on one day's trades: brokerage, STT, GST, stamp duty and the rest."""

    day: date = Field(primary_key=True)
    total: float


# -- what the research made of it -----------------------------------------------------------------


class Metric(SQLModel, table=True):
    """Every number the screens read, one row per security, rebuilt after each day's data. Returns and
    levels are on split-adjusted prices; percentages are in percent. None: not enough history."""

    symbol: str = Field(primary_key=True)
    day: date
    kind: str = Field(index=True)
    name: str
    industry: str = ""
    underlying: str = ""
    asset_class: str = ""
    close: float
    change_1d: float | None = None
    ret_1w: float | None = None
    ret_1m: float | None = None
    ret_3m: float | None = None
    ret_6m: float | None = None
    ret_1y: float | None = None
    sma20: float | None = None
    sma50: float | None = None
    sma200: float | None = None
    rsi: float | None = None
    atr_pct: float | None = None
    vol_1y: float | None = None
    max_dd: float | None = None
    beta: float | None = None  # to the Nifty 50
    from_high: float | None = None  # from the 52-week high
    from_high_20d: float | None = None
    rs: float | None = None  # percentile of the 3 and 6 month return among stocks
    volume_ratio: float | None = None  # today over the 20-day average
    deliv_pct: float | None = None
    deliv_ratio: float | None = None
    turnover_cr: float | None = None  # the 20-day median
    pe: float | None = None
    pe_rel: float | None = None  # P/E over its industry's median
    mcap_cr: float | None = None
    surveillance: str = ""
    fno: bool = False
    intraday: float | None = None  # each screen's score; None: it did not pass the screen's gates
    swing: float | None = None
    short_term: float | None = None
    long_term: float | None = None


# -- ideas, plans and trades ----------------------------------------------------------------------


class BacktestTrade(SQLModel, table=True):
    """One trade a strategy's rules would have made in the past, before costs, on adjusted prices."""

    strategy: str = Field(primary_key=True)
    symbol: str = Field(primary_key=True)
    day: date = Field(primary_key=True)  # the evening it was decided on
    version: int
    entry: float
    stop: float
    exit: float
    exit_day: date
    reason: str  # target | stop | time | ended
    held_out: bool  # in the last part of the period, which no rule was fitted to


class Idea(SQLModel, table=True):
    """What a strategy says of a stock for the next trading day, with the owner's size and its odds as of then."""

    id: int | None = Field(default=None, primary_key=True)
    day: date = Field(index=True)  # the data it is read from
    for_day: date = Field(index=True)
    horizon: str  # intraday | swing | long_term
    strategy: str
    symbol: str = Field(index=True)
    name: str
    sector: str = ""
    score: float
    close: float
    entry: float
    low: float
    high: float
    stop: float
    target: float
    target2: float
    qty: int
    hold: int  # sessions
    profit: float  # rupees at the first target, after costs
    loss: float  # rupees at the stop, after costs: negative
    costs: float
    past_trades: int
    win_rate: float | None = None  # None: not enough past trades, or never tested
    expected: float | None = None  # rupees a trade, on average, after costs
    tested: bool = False
    reasons: Any = Field(sa_column=Column(JSON))
    risk: str = ""
    invalid: str = ""


class TradePlan(SQLModel, table=True):
    """One trade from draft to close. Its status is moved only by `plans.move`, which keeps the history."""

    id: int | None = Field(default=None, primary_key=True)
    day: date = Field(index=True)  # the trading day it may be entered on
    created: float
    symbol: str = Field(index=True)
    ticker: str  # the broker's name for it: NSE:SBIN-EQ
    sector: str = ""
    horizon: str
    strategy: str
    status: str = Field(index=True)
    mode: str = ""  # paper | semi | live: fixed when it is triggered
    paper_id: int | None = None  # a real trade's: the paper trade it copies
    trigger: str  # time | price | combined
    at: str = "10:00"  # a time trigger's
    since: str = "09:30"  # a price is watched from here
    until: str = "14:30"  # and the plan expires here
    level: float | None = None  # the price to cross
    volume_x: float = 1.5  # a combined trigger's candle volume over its average
    with_index: bool = True  # and the NIFTY future above its average price of the day
    low: float
    high: float  # never bought above this
    stop: float
    target: float
    target2: float
    trail: bool = False
    qty: int
    exit_by: str | None = None  # an intraday plan's, "15:00"
    hold: int = 1  # sessions
    expected: float | None = None
    news: str = ""  # what the company announced since the plan was made
    confirmed: bool = False  # semi: the owner said yes
    close_asked: bool = False  # the owner wants out now
    triggered_at: float | None = None
    opened_at: float | None = None
    closed_at: float | None = None
    held: int = 0  # shares bought and not sold
    bought: int = 0
    entry_price: float | None = None
    exit_price: float | None = None
    stop_now: float | None = None  # after trailing
    last: float | None = None
    last_at: float | None = None
    charges: float = 0
    pnl: float | None = None  # after charges, once closed
    reason: str = ""  # of the last change
    note: str = ""  # the owner's, in the journal once it is closed
    mistake: str = ""  # a key of `journal.LABELS`, or none
    approved_by: str = ""  # agent: no person did, so it is never copied to FYERS; else the owner


class PlanEvent(SQLModel, table=True):
    """The audit log: every change of a plan, every order, every setting that lets money move."""

    id: int | None = Field(default=None, primary_key=True)
    plan_id: int | None = Field(default=None, index=True)  # None: about all of them
    at: float = Field(index=True)
    status: str
    reason: str


class PlanOrder(SQLModel, table=True):
    """An order, written down before it is sent. Its key is made from the plan, so it cannot be sent twice."""

    key: str = Field(primary_key=True)  # letters and digits: it is the broker's order tag too
    plan_id: int = Field(index=True)
    leg: str  # entry | stop | exit | outside (sold in FYERS, not by this app)
    mode: str
    side: str
    qty: int
    limit: float
    trigger: float | None = None  # a stop order's
    at: float
    status: str  # sending | open | filled | cancelled | rejected
    broker_id: str = ""
    filled: int = 0
    price: float | None = None
    message: str = ""


# -- the AI agents ----------------------------------------------------------------------------------


class AgentRun(SQLModel, table=True):
    """One run of an agent, with all that was sent and answered. Kept 90 days."""

    id: int | None = Field(default=None, primary_key=True)
    agent: str = Field(index=True)
    started_at: float = Field(index=True)
    status: str = "running"  # running | done | failed
    ms: float | None = None
    summary: str = ""
    error: str = ""
    model: str = ""  # the one that answered
    tokens_in: int = 0
    tokens_out: int = 0
    calls: int = 0
    cost: float | None = None  # dollars; None: the model has no known price
    steps: Any = Field(sa_column=Column(JSON))  # [{at, text}]
    sent: str = ""
    answer: Any = Field(default=None, sa_column=Column(JSON))


class AgentDecision(SQLModel, table=True):
    """What an agent said of one trade, and how that trade went, taken or not."""

    id: int | None = Field(default=None, primary_key=True)
    run_id: int = Field(default=0, index=True)
    agent: str = Field(default="", index=True)
    at: float = 0
    day: date = Field(index=True)  # the trading day it is for
    symbol: str = Field(index=True)
    strategy: str = ""
    plan_id: int | None = None
    action: str  # good | neutral | bad | take | skip | wait | hold | close | raise_stop | propose
    confidence: int
    reason: str
    risk: str = ""
    setup: Any = Field(default=None, sa_column=Column(JSON))  # the levels, to score it by
    outcome: str = ""  # won | lost | not entered | no prices; "" until it is over
    result_pct: float | None = None  # after costs


# -- the watchlist, company news and the PDF reports ------------------------------------------------


class Watch(SQLModel, table=True):
    """A stock the owner watches. An alert is told once and then cleared."""

    symbol: str = Field(primary_key=True)
    added: float
    note: str = ""
    above: float | None = None  # told when the price gets here
    below: float | None = None
    set_at: float | None = None  # when the levels were set
    last: float | None = None
    last_at: float | None = None
    hit: str = ""  # the last alert
    hit_at: float | None = None


class News(SQLModel, table=True):
    """What a company told NSE. Kept 30 days."""

    id: str = Field(primary_key=True)  # NSE's number for it
    symbol: str = Field(index=True)
    name: str = ""
    at: float = Field(index=True)
    subject: str
    text: str = ""  # NSE's own summary of the filing, else its one line
    url: str = ""
    weight: int = Field(index=True)  # 2 can move the price | 1 other | 0 routine


class Report(SQLModel, table=True):
    """A report as a PDF. Made again, it replaces the one of the same day."""

    kind: str = Field(primary_key=True)  # daily | weekly
    day: date = Field(primary_key=True)  # the data's day, or the week's Monday
    title: str
    made_at: float
    pdf: bytes = Field(sa_column=Column(LargeBinary, nullable=False))
    mailed_at: float | None = None
    mailed_to: str = ""
