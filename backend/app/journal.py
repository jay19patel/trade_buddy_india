"""The trade journal: every finished trade writes itself down, the owner adds a note and what went wrong,
and the week is summed up. Paper and real money are never added together."""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta
from typing import Any, Literal

from sqlmodel import col, func, select

from app import plans
from app.backtest import engine
from app.core.db import session
from app.core.models import TradePlan
from app.errors import Refused
from app.market.calendar import IST

Mistake = Literal["", "entry_jaldi", "stop_paas", "stop_door", "jaldi_becha", "news_ignore", "mood_ke_khilaf", "plan_toda", "other"]
LABELS = {
    "entry_jaldi": "Wrong or early entry", "stop_paas": "Stop too close", "stop_door": "Stop too far", "jaldi_becha": "Sold too early", "news_ignore": "Ignored the news",
    "mood_ke_khilaf": "Against the market mood", "plan_toda": "Did not follow the plan", "other": "Something else",
}


def write(id: int, note: str, mistake: str) -> None:
    if plans.get(id).status != "CLOSED":
        raise Refused("only a finished trade has a place in the journal")
    plans.put(id, note=note, mistake=mistake)


def reward(p: TradePlan) -> float | None:
    """What it made, in times of what it risked."""
    risk = ((p.entry_price or 0) - p.stop) * p.bought
    return round((p.pnl or 0) / risk, 2) if risk > 0 else None


def _rupees(v: float) -> str:
    return f"{'-' if v < 0 else '+'}₹{abs(v):,.0f}"


def _average(rows: list[TradePlan]) -> float | None:
    known = [r for p in rows if (r := reward(p)) is not None]
    return round(sum(known) / len(known), 2) if known else None


def _rules(rows: list[TradePlan], records: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Each strategy's trades to date beside its backtest. Judged from 30 trades up, as a backtest is."""
    out = []
    for r in plans.sum_up(rows)["strategies"]:
        known = records.get(r["strategy"])
        tested = known["held_out"] if known and known["enough"] else None
        out.append(r | {
            "label": known["label"] if known else r["strategy"], "avg_r": _average([p for p in rows if p.strategy == r["strategy"]]),
            "backtest_win_rate": tested["win_rate"] if tested else None, "backtest_trades": tested["trades"] if tested else 0,
            "verdict": "few" if r["trades"] < engine.ENOUGH else "works" if r["pnl"] > 0 else "loses",
        })
    return sorted(out, key=lambda r: -r["pnl"])


def _lessons(week: list[TradePlan], so_far: int, by: list[dict[str, Any]], exits: Counter[str], mistakes: list[dict[str, Any]], labels: dict[str, str]) -> list[str]:
    """What the week's numbers say, in words. Nothing that they do not."""
    if not week:
        return ["No trades closed this week."]
    out = [f"Trades closed: {len(week)} ({', '.join(f'{n} {why}' for why, n in exits.most_common())})."]
    best, worst = max(by, key=lambda r: r["pnl"]), min(by, key=lambda r: r["pnl"])
    if best["pnl"] > 0:
        out.append(f"Best rule: {labels.get(best['strategy'], best['strategy'])}, {_rupees(best['pnl'])} ({best['won']}/{best['trades']} won).")
    if worst["pnl"] < 0:
        out.append(f"Worst rule: {labels.get(worst['strategy'], worst['strategy'])}, {_rupees(worst['pnl'])} ({worst['won']}/{worst['trades']} won).")
    if mistakes:
        out.append(f"Costliest mistake: {mistakes[0]['label']}, {_rupees(mistakes[0]['pnl'])} (trades: {mistakes[0]['trades']}).")
    if blank := sum(not p.note and not p.mistake for p in week):
        out.append(f"Trades without a note: {blank}.")
    if so_far < engine.ENOUGH:
        out.append(f"Trades so far: only {so_far}. Do not judge any rule before {engine.ENOUGH}.")
    return out


def review(day: date) -> dict[str, Any]:
    """The week, Monday to Sunday, that this day is in."""
    monday = day - timedelta(days=day.weekday())
    start = datetime.combine(monday, datetime.min.time(), IST)
    since, until = start.timestamp(), (start + timedelta(days=7)).timestamp()
    with session() as s:
        closed = s.exec(select(TradePlan).where(TradePlan.status == "CLOSED", col(TradePlan.closed_at) < until).order_by(col(TradePlan.closed_at))).all()
        missed = s.exec(select(TradePlan.status, func.count()).where(
            TradePlan.day >= monday, TradePlan.day < monday + timedelta(days=7), col(TradePlan.status).in_(("SKIPPED", "EXPIRED", "FAILED")), col(TradePlan.paper_id).is_(None),
        ).group_by(TradePlan.status)).all()
    records = engine.stats()
    labels = {name: r["label"] for name, r in records.items()}

    def part(rows: list[TradePlan]) -> dict[str, Any]:
        week = [p for p in rows if (p.closed_at or 0) >= since]
        total = plans.sum_up(week)
        # A sale's reason is "target: sold at ₹...".
        exits = Counter(p.reason.partition(":")[0] for p in week)
        mistakes = sorted((
            {"mistake": m, "label": LABELS[m], "trades": len(own), "pnl": sum(p.pnl or 0 for p in own)}
            for m in LABELS if (own := [p for p in week if p.mistake == m])
        ), key=lambda r: r["pnl"])
        return total | {
            "avg_r": _average(week), "mistakes": mistakes, "rules": _rules(rows, records), "lessons": _lessons(week, len(rows), total["strategies"], exits, mistakes, labels),
            "rows": [p.model_dump() | {"r": reward(p), "label": labels.get(p.strategy, p.strategy)} for p in reversed(week)],
        }
    return {
        "week": monday, "until": monday + timedelta(days=6), "missed": dict(missed), "mistakes": LABELS,
        "paper": part([p for p in closed if p.mode == "paper"]), "real": part([p for p in closed if p.mode != "paper"]),
    }
