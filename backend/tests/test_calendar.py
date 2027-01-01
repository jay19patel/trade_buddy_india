"""Trading days: weekends, NSE's list, and the owner's changes over it."""

from __future__ import annotations

import json
from datetime import date, time

import pytest

from app.core.db import session
from app.core.models import BoardMeeting, CalendarDay
from app.errors import NotFound, Refused, SettingsError
from app.market import calendar
from app.nse import datasets
from app.settings import Settings, apply_changes


@pytest.mark.parametrize(("after", "expected"), [
    (date(2027, 1, 1), date(2027, 1, 4)),  # a Friday: not Saturday
    (date(2027, 4, 13), date(2027, 4, 16)),  # two holidays in a row
    (date(2027, 10, 28), date(2027, 11, 1)),  # Muhurat is a session, not a day to plan for
])
def test_the_next_trading_day(after: date, expected: date) -> None:
    assert calendar.next_trading_day(after) == expected


def test_a_muhurat_day_has_files_but_no_hours_until_they_are_entered() -> None:
    day = date(2027, 10, 29)
    assert calendar.has_session(day) and not calendar.trading_day(day) and calendar.hours(day) is None
    calendar.save(day, "Muhurat", "special", "18:00", "19:00")
    assert calendar.hours(day).closes == time(19)
    for opens, closes in (("18:00", None), ("19:00", "18:00")):
        with pytest.raises(Refused):
            calendar.save(day, "Muhurat", "special", opens, closes)


def test_stocks_in_fno_stop_before_the_others() -> None:
    h = calendar.hours(date(2027, 1, 4))
    assert (h.opens, h.fno_closes, h.closes, h.auction_ends) == (time(9, 15), time(15, 15), time(15, 30), time(15, 35))
    assert calendar.hours(date(2027, 1, 26)) is None
    with pytest.raises(SettingsError, match="market times"):
        apply_changes(Settings(), {"market_opens": "16:00"})
    with pytest.raises(SettingsError, match="fno_closes"):
        apply_changes(Settings(), {"fno_closes": "3:15"})


def test_a_weekend_session_can_be_added_and_taken_away_but_not_nses_own_day() -> None:
    saturday = date(2027, 2, 6)
    calendar.save(saturday, "Budget", "full", None, None)
    assert calendar.next_trading_day(date(2027, 2, 5)) == saturday
    calendar.remove(saturday)
    assert not calendar.trading_day(saturday)
    with pytest.raises(Refused):
        calendar.remove(date(2027, 1, 26))
    with pytest.raises(NotFound):
        calendar.remove(saturday)


def nse_list(*days: tuple[str, str]) -> bytes:
    def rows(found: tuple[tuple[str, str], ...]) -> list[dict[str, str]]:
        return [{"tradingDate": d, "description": n} for d, n in found]
    return json.dumps({"CBM": rows((("19-Feb-2027", "Bank holiday"),)), "CM": rows(days)}).encode()


def test_nses_list_moves_its_own_days_and_leaves_the_owners(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(datasets, "today", lambda: date(2027, 3, 1))
    calendar.save(date(2027, 3, 22), "Open after all", "full", None, None)
    rows = datasets.holidays(nse_list(("11-Mar-2027", "Id-Ul-Fitr"), ("22-Mar-2027", "Holi"), ("29-Oct-2027", "Diwali Laxmi Pujan*")), date(2027, 3, 1))
    with session() as s:
        datasets.store_holidays(s, rows)
        s.commit()
        assert s.get(CalendarDay, date(2027, 3, 10)) is None and s.get(CalendarDay, date(2027, 3, 11)).kind == "closed"  # Eid moved
        assert s.get(CalendarDay, date(2027, 2, 19)) is None  # the bond market's
        assert s.get(CalendarDay, date(2027, 3, 22)).kind == "full"
        assert s.get(CalendarDay, date(2027, 10, 29)).kind == "special"
        assert s.get(CalendarDay, date(2027, 1, 26))  # the past is left as it was


def test_a_results_day_that_moved_is_only_on_its_new_day(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(datasets, "today", lambda: date(2027, 1, 4))
    with session() as s:
        for day in (date(2027, 1, 4), date(2027, 1, 11), date(2027, 1, 20)):
            s.add(BoardMeeting(symbol="TCS", day=day, purpose="Financial Results"))
        s.commit()
        datasets.store_meetings(s, [{"symbol": "TCS", "day": date(2027, 1, 14), "purpose": "Financial Results"}])
        s.commit()
        s.expire_all()
        assert [m.day.day for m in s.exec(datasets.select(BoardMeeting).order_by(BoardMeeting.day))] == [4, 14]  # today's is kept
