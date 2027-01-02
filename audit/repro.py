"""Audit ke P0/P1 findings ka reproduction. Koi network nahi, koi asli DB nahi, koi asli order nahi:
broker yahin likha hua nakli hai aur DB temp folder mein hai.

    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=backend <venv>/bin/python audit/repro.py
"""
import logging
import os
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from datetime import time as clock

os.environ["LIVE_TRADING"] = "false"
os.environ["DB_PATH"] = tempfile.mkdtemp() + "/audit.db"
logging.disable(logging.CRITICAL)

import httpx
from sqlmodel import select

from app import plans, risk, settings, trader
from app.backtest import costs
from app.brokers import account, paper
from app.brokers.base import Order, State
from app.brokers.fyers_orders import FyersOrders
from app.config import get_config
from app.core import db
from app.core.models import CorporateAction, EquityDay, PlanOrder, TradePlan
from app.errors import BrokerError
from app.market import calendar
from app.market.calendar import IST
from app.triggers import Quote

DAY = date(2027, 1, 4)
told = []
trader.tell = lambda subject, text, level="info": told.append(f"{subject}: {text}")
calendar.today = risk.today = lambda: DAY
risk.not_allowed = lambda mode: ""  # sirf isi script mein: neeche ka broker nakli hai
risk.unproven = lambda p, mode: ""  # fix ke baad ka gate (F-11); yahan bhi sirf nakli broker


def at(hhmm, day=DAY):
    return datetime.combine(day, clock.fromisoformat(hhmm), IST)


class Feed:
    price = opened = 100.0
    n = 0

    def quotes(self, names, now):
        self.n += 1
        return {s: (Quote(self.price, self.opened, 99), self.n) for s in names}

    def candles(self, *_):
        return []


class Fake:
    """Broker jo orders yaad rakhta hai; `exit_says` bikri ke limit order ka jawab hai."""

    def __init__(self):
        self.sent, self.book, self.exit_says, self.on_cancel, self.look_fails = [], {}, None, None, set()

    def place(self, o):
        self.sent.append(o)
        self.book[o.key] = State("open", broker_id=o.key) if o.stop is not None else (self.exit_says or State("filled", o.qty, o.limit)) if o.side == "sell" else State("filled", o.qty, o.limit)
        return self.book[o.key]

    def look(self, o, _):
        if o.symbol in self.look_fails:
            raise RuntimeError("unexpected (jaise sqlite locked ya KeyError)")
        return self.book.get(o.key)

    past = lambda self, o, *_: self.book.get(o.key)
    orders = lambda self, *_: []

    def cancel(self, o, _):
        if self.on_cancel:
            self.on_cancel(o)
        have = self.book[o.key]
        if have.status == "open":
            self.book[o.key] = State("cancelled", have.filled, have.price)
        return self.book[o.key]


def setup(mode="live"):
    get_config.cache_clear()
    os.environ["DB_PATH"] = tempfile.mkdtemp() + "/audit.db"
    db.init_db(get_config().db_path)
    settings.save(settings.load().model_copy(update={"mode": mode}))
    fake, feed = Fake(), Feed()
    trader.broker = lambda m, price: paper.Paper(price) if m == "paper" else fake
    told.clear()
    return fake, feed, trader.Trader(feed)


def plan(status="APPROVED", **kw):
    row = dict(day=DAY, created=0, symbol="SBIN", ticker="NSE:SBIN-EQ", sector="Banks", horizon="swing", strategy="short_term_trend", status=status,
               trigger="time", low=99, high=101, stop=95, target=110, target2=115, qty=100, hold=20)
    with db.session() as s:
        p = TradePlan(**row | kw)
        s.add(p)
        s.commit()
    return p


def real(p):
    with db.session() as s:
        return s.exec(select(TradePlan).where(TradePlan.paper_id == p.id)).one()


def title(t):
    print(f"\n== {t}")


def a_rejected_exits():
    title("A. Exit 3 baar reject -> app position chhod deta hai, stop pehle hi cancel")
    fake, feed, t = setup()
    p = plan()
    t.tick(at("10:00"))
    fake.exit_says = State("rejected", message="price outside circuit limits")
    feed.price = 94.9
    for s in range(0, 15, 3):
        t.tick(at(f"10:30:{s:02d}"))
    r = real(p)
    stop = [v.status for k, v in fake.book.items() if "S" in k]
    print(f"   real plan={r.status} held={r.held} broker stop={stop} exit orders={sum('X' in o.key for o in fake.sent)}")
    print(f"   {r.reason}")


def b_rate_limit():
    title("B. 429 rate limit order par 'rejected' ban jata hai, pause nahi lagta")
    api = FyersOrders("APP", "tok", httpx.MockTransport(lambda r: httpx.Response(429, json={"s": "error", "code": -429, "message": "limit"})), 0)
    try:
        print("  ", api.place(Order("TB1X1", "NSE:SBIN-EQ", "sell", 10, 99, False)))
    except BrokerError as exc:
        print("   raise hua, 'rejected' nahi:", type(exc).__name__)


def c_oversell():
    title("C. Stop tukdon mein fill ho raha ho -> usko cancel karke naya stop bache shares se bada")
    fake, feed, t = setup()
    p = plan()
    t.tick(at("10:00"))
    key = f"TB{real(p).id}S1"
    fake.book[key] = State("open", 40, 95.0, key)  # 40 bik chuke, app ne yahi dekha

    def more(o):
        if o.key == key:
            fake.book[key] = State("open", 70, 95.0, key)  # dekhne aur cancel ke beech 30 aur bike
    fake.on_cancel = more
    feed.price = 95.1
    t.tick(at("10:30"))
    print(f"   kharide=100, stop ne 70 beche, bache 30; naya stop qty={fake.sent[-1].qty} ({fake.sent[-1].key})")


def closed_at(price):
    with db.session() as s:
        s.add(EquityDay(symbol="SBIN", day=DAY - timedelta(days=3), series="EQ", prev_close=price, open=price, high=price, low=price, close=price, volume=1, turnover_cr=1))
        s.commit()


def d_day_loss():
    title("D. 'Day loss' mein purane dino ka P&L")
    setup("paper")
    old = at("10:00", DAY - timedelta(days=7)).timestamp()
    seen = at("10:00").timestamp()
    closed_at(79)
    plan("OPEN", mode="paper", bought=100, held=100, entry_price=100, last=79, last_at=seen, stop_now=70, opened_at=old)
    st = risk.state("paper")
    print(f"   aaj price hila hi nahi (kal bhi 79): day pnl={st['pnl']:.0f}, limit={-st['limit']:.0f}, limit_hit={risk.limit_hit(st)}")
    setup("paper")
    closed_at(180)
    plan("OPEN", mode="paper", bought=100, held=100, entry_price=100, last=140, last_at=seen, stop_now=95, opened_at=old)
    print(f"   kal 180 tha, aaj 140 (aaj ka nuksan 4000): day pnl={risk.state('paper')['pnl']:+.0f}, limit_hit={risk.limit_hit(risk.state('paper'))}")


def e_split():
    title("E. 1:1 bonus ka ex-date, position open")
    _, feed, t = setup("paper")
    p = plan()
    t.tick(at("10:00"))
    with db.session() as s:
        s.add(CorporateAction(symbol="SBIN", ex_date=DAY + timedelta(days=1), subject="Bonus 1:1"))
        s.commit()
    feed.price = feed.opened = 50.0
    t.tick(at("09:16", DAY + timedelta(days=1)))
    q = plans.get(p.id)
    print(f"   status={q.status} reason={q.reason!r} pnl={q.pnl or 0:.0f} held={q.held} stop={q.stop_now} (asli nuksan lagbhag 0)")


def f_kill_switch():
    title("F. Stop + close all jab order ORDER_PLACED mein ho")
    _, feed, t = setup("paper")
    p = plan("ORDER_PLACED", mode="paper", triggered_at=at("10:00").timestamp())
    with db.session() as s:
        s.add(PlanOrder(key=f"TB{p.id}E", plan_id=p.id, leg="entry", mode="paper", side="buy", qty=100, limit=101, at=at("10:00").timestamp(), status="open"))
        s.commit()
    risk.stop(close_all=True)
    for s in (3, 6, 9):
        t.tick(at(f"10:00:0{s}"))
    q = plans.get(p.id)
    print(f"   status={q.status} held={q.held} close_asked={q.close_asked}")


def g_one_bad():
    title("G. Ek plan ka anjaan exception baaki positions ka exit rok deta hai")
    fake, feed, t = setup()
    bad, good = plan(), plan(symbol="INFY", ticker="NSE:INFY-EQ", sector="IT")
    t.tick(at("10:00"))
    fake.look_fails = {"NSE:SBIN-EQ"}
    err = "koi nahi"
    feed.price = 94
    for s in range(0, 9, 3):
        try:
            t.tick(at(f"10:30:0{s}"))
        except RuntimeError as exc:
            err = exc
    print(f"   tick error={err}; INFY real={real(good).status} (stop 95, price 94), exit bheja={any(o.symbol == 'NSE:INFY-EQ' and 'X' in o.key for o in fake.sent)}")


def g2_unknown_status():
    title("G2. G ka asli raasta: order history ka anjaan status KeyError deta hai, BrokerError nahi")
    row = {"id_fyers": "7", "trade_date_time": "04-Jan-2027 10:00:00", "symbol": "NSE:SBIN-EQ", "transaction_type": "SELL", "qty": 1, "tradedqty": 0,
           "status": "Modified", "product_type": "CNC"}
    api = FyersOrders("APP", "tok", httpx.MockTransport(lambda r: httpx.Response(200, json={"s": "ok", "data": [row]})), 0)
    try:
        api.past(Order("TB1S1", "NSE:SBIN-EQ", "sell", 1, 0, False, 95), "7", DAY)
    except Exception as exc:
        print("  ", type(exc).__name__, exc)


def h_no_login():
    title("H. Agli subah FYERS login nahi -> swing position par naya stop nahi")
    fake, feed, t = setup()
    p = plan()
    t.tick(at("10:00"))
    before = len(fake.sent)
    fake.book = {k: State("cancelled", broker_id=k) if v.status == "open" else v for k, v in fake.book.items()}  # DAY order raat ko khatam

    def dead(*_):
        raise account.NotConnected("log in to FYERS first")
    feed.quotes = dead
    for m in ("09:15", "11:00", "15:00"):
        t.tick(at(m, DAY + timedelta(days=1)))
    print(f"   agle din bheje gaye stop orders={len(fake.sent) - before}, held={real(p).held}, alert={told[-1][:70]!r}")


def i_charges():
    title("I. Charges haath se (formula yahan alag likha hai)")
    for name, b, s, q, intra in (("delivery", 800, 840, 25, False), ("intraday", 500, 495, 40, True), ("delivery", 101, 94.95, 198, False)):
        B, S = b * q, s * q
        brk = sum(min(20, v * (0.0003 if intra else 0.003)) for v in (B, S))
        fee = (B + S) * (0.000030699 + 0.000001)
        stt = S * 0.00025 if intra else (B + S) * 0.001
        stamp = B * (0.00003 if intra else 0.00015)
        mine = brk + fee + 0.18 * (brk + fee) + stt + stamp + (0 if intra else 14.75)
        print(f"   {name} {q} @ {b}->{s}: haath={mine:.2f} code={costs.charges(B, S, intra):.2f} net P&L={S - B - mine:.2f}")


if __name__ == "__main__":
    began = time.time()
    for f in (a_rejected_exits, b_rate_limit, c_oversell, d_day_loss, e_split, f_kill_switch, g_one_bad, g2_unknown_status, h_no_login, i_charges):
        try:
            f()
        except Exception as exc:
            print("   SCRIPT ERROR", type(exc).__name__, exc, file=sys.stdout)
    print(f"\n{time.time() - began:.1f}s")
