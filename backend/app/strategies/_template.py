"""Copy this file to `app/strategies/<your_name>.py`, rename the class, set `name`, fill in `decide()`.
This copy is never registered: modules whose name starts with "_" are skipped.

`decide()` is pure: closed bars in, a `Decision` out. No clock, network, database or state between bars.
Its stop sits where the idea is wrong, and it says why it did nothing as carefully as why it trades.
"""

from __future__ import annotations

from pydantic import Field

from app.market.indicators import atr
from app.strategies.base import Context, Decision, Params, Strategy, none


class TemplateParams(Params):
    lookback: int = Field(55, ge=10, le=200, description="Days whose high a close must clear")
    stop_atr: float = Field(2.0, ge=0.5, le=5, description="Stop this many ATRs below the entry")
    reward_r: float = Field(3.0, ge=1, le=10, description="Target this many times the risk")


class DonchianBreakout(Strategy):
    name = "template_donchian"
    label = "Donchian breakout (template)"
    summary = "A close above the highest high of the last `lookback` days: buy, stop a few ATRs below."
    horizon = "swing"
    hold = 20
    Params = TemplateParams

    def decide(self, ctx: Context) -> Decision:
        bars = ctx.bars
        if len(bars) < self.p.lookback + 15:
            return none(f"needs {self.p.lookback + 15} bars, has {len(bars)}")
        high = max(b.high for b in bars[-self.p.lookback - 1:-1])
        price = bars[-1].close
        if price <= high:
            return none(f"no close above the {self.p.lookback}-day high {high:,.2f}")
        risk = self.p.stop_atr * atr([b.high for b in bars], [b.low for b in bars], [b.close for b in bars])[-1]
        return Decision("buy", f"closed above the {self.p.lookback}-day high {high:,.2f}",
                        entry=price, stop=round(price - risk, 2), target=round(price + self.p.reward_r * risk, 2))
