"""A busy stock that closed strong, bought the next morning if it passes the day's high."""

from __future__ import annotations

from pydantic import Field

from app.market.indicators import atr
from app.strategies.base import Context, Decision, Params, Strategy, none


class BreakoutParams(Params):
    volume: float = Field(1.5, ge=1, le=5, description="Times its 20-day average volume")
    least_atr: float = Field(1.5, ge=0.5, le=5, description="Daily range in %, at least")
    most_atr: float = Field(6.0, ge=2, le=15, description="Daily range in %, at most")
    stop_atr: float = Field(0.5, ge=0.2, le=2, description="Stop this many daily ranges below the entry")
    chase_atr: float = Field(0.15, ge=0.05, le=1, description="Bought no higher than this many ranges over the level")


class IntradayBreakout(Strategy):
    name = "intraday_breakout"
    label = "Previous day's high breakout"
    summary = "Closed near its high on heavy volume: buy the next day above that high, out the same day."
    horizon = "intraday"
    hold = 1
    breakout = True
    Params = BreakoutParams

    def decide(self, ctx: Context) -> Decision:
        bars = ctx.bars
        if len(bars) < 51:
            return none(f"needs 51 bars, has {len(bars)}")
        last, closes = bars[-1], [b.close for b in bars]
        usual = sum(b.volume for b in bars[-21:-1]) / 20
        if not usual or last.volume < self.p.volume * usual:
            return none("volume is ordinary")
        spread = last.high - last.low
        if not spread or (last.close - last.low) / spread < 0.7:
            return none("did not close near its high")
        if last.close <= sum(closes[-20:]) / 20:
            return none("below its 20-day average")
        ranges = atr([b.high for b in bars], [b.low for b in bars], closes)[-1]
        move = 100 * ranges / last.close
        if not self.p.least_atr <= move <= self.p.most_atr:
            return none(f"moves {move:.1f}% a day: too little or too much")
        entry, risk = last.high * 1.001, self.p.stop_atr * ranges
        return Decision(
            "buy", "closed near its high on heavy volume", entry=entry, low=entry, high=entry + self.p.chase_atr * ranges,
            stop=entry - risk, target=entry + 2.25 * risk, target2=entry + 3.5 * risk,
            reasons=(f"Volume {last.volume / usual:.1f}x of its 20-day average", "Closed in the top 30% of the day's range",
                     f"Above its 20-day average, and moves {move:.1f}% a day"),
            risk="False breakout: it passes the level and falls back the same day.",
            invalid=f"It opens above ₹{entry + self.p.chase_atr * ranges:,.2f}, or falls below ₹{entry - risk:,.2f} before the entry.",
        )
