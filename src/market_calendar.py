from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
NSE_OPEN = dt.time(9, 15)


def now_ist() -> dt.datetime:
    return dt.datetime.now(IST)


def next_market_open(reference: dt.datetime, window_minutes: int = 10) -> dt.datetime:
    """Next NSE 9:15 IST open whose [open, open+window_minutes) hasn't already elapsed.

    Weekends are skipped. NSE trading holidays are NOT accounted for -
    check the exchange holiday calendar yourself around long weekends.
    """
    ref = reference.astimezone(IST)
    candidate = ref.replace(hour=NSE_OPEN.hour, minute=NSE_OPEN.minute, second=0, microsecond=0)

    if candidate.weekday() < 5:
        window_end = candidate + dt.timedelta(minutes=window_minutes)
        if ref < window_end:
            return candidate

    candidate += dt.timedelta(days=1)
    while candidate.weekday() >= 5:
        candidate += dt.timedelta(days=1)
    return candidate
