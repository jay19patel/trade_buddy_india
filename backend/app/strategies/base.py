"""What a strategy is. Every file in this package that defines a concrete subclass of `Strategy` is a
strategy: the registry finds it. A file whose name starts with "_" is never registered.

A strategy only proposes. `decide()` reads closed bars and returns a `Decision`: no trade with the
reason, or a side with its own stop and target. It never places an order, sizes, or reads an account,
so a backtest will run exactly the code that trades.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict

from app.research.prices import Bar


class Params(BaseModel):
    """A strategy's tunable numbers: defaults and bounds."""

    model_config = ConfigDict(extra="forbid", frozen=True)


@dataclass(frozen=True)
class Context:
    symbol: str
    bars: list[Bar]  # closed daily bars, split-adjusted, oldest first
    cost_pct: float = 0.0  # one round trip, % of the trade's value


@dataclass(frozen=True)
class Decision:
    side: str | None  # buy | sell | None
    reason: str
    entry: float | None = None  # the close it decided on
    stop: float | None = None
    target: float | None = None


def none(reason: str) -> Decision:
    return Decision(None, reason)


class Strategy(ABC):
    name: ClassVar[str]  # stable: whatever is stored about a strategy keys off it
    version: ClassVar[int] = 1  # bump when decide() changes what it trades
    label: ClassVar[str]
    summary: ClassVar[str]
    horizon: ClassVar[str]  # intraday | swing | short_term | long_term
    Params: ClassVar[type[Params]] = Params

    def __init__(self, params: dict[str, Any] | None = None) -> None:
        self.p: Any = self.Params.model_validate(params or {})

    @abstractmethod
    def decide(self, ctx: Context) -> Decision: ...
