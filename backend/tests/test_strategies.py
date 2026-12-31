from __future__ import annotations

from datetime import date, timedelta

from app.research.prices import Bar
from app.strategies import registry
from app.strategies._template import DonchianBreakout
from app.strategies.base import Context


def bars(closes: list[float]) -> list[Bar]:
    return [Bar(date(2026, 1, 1) + timedelta(days=i), c, c + 1, c - 1, c, 1, 1, None) for i, c in enumerate(closes)]


def test_the_template_fires_and_refuses_with_its_levels_on_the_right_sides() -> None:
    d = DonchianBreakout().decide(Context("X", bars([100.0] * 80 + [110.0])))
    assert d.side == "buy" and d.stop < d.entry < d.target
    assert DonchianBreakout().decide(Context("X", bars([100.0] * 81))).side is None
    assert "needs" in DonchianBreakout().decide(Context("X", bars([100.0]))).reason


def test_the_template_is_not_registered() -> None:
    assert "template_donchian" not in registry.classes()
