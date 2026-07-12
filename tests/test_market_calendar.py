import datetime as dt

from src.market_calendar import IST, next_market_open


def _ist(y, m, d, h, mi):
    return dt.datetime(y, m, d, h, mi, tzinfo=IST)


def test_before_open_returns_same_day():
    ref = _ist(2026, 7, 13, 8, 0)  # Monday, before open
    assert next_market_open(ref) == _ist(2026, 7, 13, 9, 15)


def test_within_window_returns_same_day():
    ref = _ist(2026, 7, 13, 9, 18)  # Monday, inside 10-min window
    assert next_market_open(ref, window_minutes=10) == _ist(2026, 7, 13, 9, 15)


def test_after_window_rolls_to_next_weekday():
    ref = _ist(2026, 7, 13, 9, 30)  # Monday, window already elapsed
    assert next_market_open(ref, window_minutes=10) == _ist(2026, 7, 14, 9, 15)


def test_weekend_rolls_to_monday():
    ref = _ist(2026, 7, 18, 10, 0)  # Saturday 2026-07-18
    result = next_market_open(ref)
    assert result == _ist(2026, 7, 20, 9, 15)
    assert result.weekday() == 0


def test_friday_after_window_rolls_to_monday():
    ref = _ist(2026, 7, 17, 12, 0)  # Friday, well after open
    result = next_market_open(ref)
    assert result == _ist(2026, 7, 20, 9, 15)
