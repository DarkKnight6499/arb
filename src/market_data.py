from __future__ import annotations

import datetime as dt
import functools
import random
import time
from typing import Callable, Optional, TypeVar

T = TypeVar("T")

AMFI_NAV_URL = "https://www.amfiindia.com/spages/NAVAll.txt"


def with_retry(attempts: int = 3, base_delay: float = 1.0) -> Callable[[Callable[..., T]], Callable[..., T]]:
    """Retry a flaky network call with exponential backoff + jitter."""

    def decorator(fn: Callable[..., T]) -> Callable[..., T]:
        @functools.wraps(fn)
        def wrapper(*args, **kwargs) -> T:
            last_exc: Optional[Exception] = None
            for attempt in range(attempts):
                try:
                    return fn(*args, **kwargs)
                except Exception as exc:  # noqa: BLE001
                    last_exc = exc
                    if attempt == attempts - 1:
                        break
                    delay = base_delay * (2**attempt) + random.uniform(0, base_delay)
                    time.sleep(delay)
            assert last_exc is not None
            raise last_exc

        return wrapper

    return decorator


@with_retry(attempts=3, base_delay=1.5)
def last_trade_price(ticker: str) -> float:
    """Fetch latest close/last price using Yahoo Finance history fallback."""
    import yfinance as yf

    data = yf.Ticker(ticker).history(period="1d", interval="1m")
    if data.empty:
        # Market may be closed / illiquid minute bars missing; fall back to daily.
        data = yf.Ticker(ticker).history(period="5d", interval="1d")
    if data.empty:
        raise RuntimeError(f"No data found for {ticker}")
    return float(data["Close"].dropna().iloc[-1])


@with_retry(attempts=3, base_delay=1.5)
def fetch_history(ticker: str, period: str, interval: str):
    import yfinance as yf

    data = yf.Ticker(ticker).history(period=period, interval=interval)
    if data.empty:
        raise RuntimeError(f"No history for {ticker} (period={period}, interval={interval})")
    return data


class AmfiNavCache:
    """Fetches AMFI's daily NAVAll.txt once and caches it for a TTL.

    AMFI publishes one NAV per scheme per business day, so there's no
    point re-downloading the ~10k-line file on every poll.
    """

    def __init__(self, ttl_seconds: int = 3600) -> None:
        self._ttl = ttl_seconds
        self._fetched_at: Optional[float] = None
        self._rows: list[str] = []

    @with_retry(attempts=3, base_delay=2.0)
    def _download(self) -> list[str]:
        import requests

        resp = requests.get(AMFI_NAV_URL, timeout=15)
        resp.raise_for_status()
        return resp.text.splitlines()

    def _ensure_fresh(self) -> None:
        now = time.time()
        if self._fetched_at is None or (now - self._fetched_at) > self._ttl:
            self._rows = self._download()
            self._fetched_at = now

    def lookup(self, name_hint: str) -> tuple[float, dt.date]:
        """Return (nav, nav_date) for the scheme whose name exactly matches name_hint.

        Exact match (case-insensitive, whitespace-normalized) rather than a
        substring check: AMFI lists near-duplicate scheme names (e.g. a
        "Nippon India Silver ETF" alongside a "Nippon India Silver ETF FOF"
        fund-of-fund whose name contains the ETF's name as a substring), and
        a loose match silently picks the wrong one.
        """
        self._ensure_fresh()
        needle = " ".join(name_hint.split()).lower()
        for line in self._rows:
            fields = line.split(";")
            if len(fields) < 6:
                continue
            scheme_name = " ".join(fields[3].split())
            if scheme_name.lower() == needle:
                nav = float(fields[4])
                nav_date = dt.datetime.strptime(fields[5].strip(), "%d-%b-%Y").date()
                return nav, nav_date
        raise RuntimeError(f"No AMFI scheme found with exact name {name_hint!r}")
