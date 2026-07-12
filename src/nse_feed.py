from __future__ import annotations

import time
from typing import Optional

from src.market_data import with_retry

NSE_HOME_URL = "https://www.nseindia.com"
NSE_QUOTE_URL = "https://www.nseindia.com/api/quote-equity"

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/get-quotes/equity",
}


class NseLiveFeed:
    """Polls NSE's public quote-equity JSON endpoint for near-real-time LTP.

    Free, no broker account needed - but this is an UNOFFICIAL endpoint the
    NSE website itself uses, not a supported/documented API.

    As tested (2026-07): nseindia.com sits behind Akamai Bot Manager and
    returns 403 on the plain homepage request itself, before even reaching
    the quote API - cookie priming + browser-like headers aren't enough to
    get past it. This class is left in place (parsing logic is unit
    tested, off by default, zero cost to keep) in case Akamai's posture
    changes or you want to adapt it with your own working cookie/header
    combo, but treat it as non-functional out of the box today. Don't try
    to defeat the bot detection (TLS/JA3 spoofing etc.) - at that point
    it's cheaper and more reliable to open a free broker API account
    (Upstox/Angel One/Dhan) instead.
    """

    def __init__(self, cookie_refresh_seconds: int = 300) -> None:
        import requests

        self._session = requests.Session()
        self._session.headers.update(BROWSER_HEADERS)
        self._cookie_refresh_seconds = cookie_refresh_seconds
        self._cookies_fetched_at: Optional[float] = None
        self._refresh_cookies()

    def _refresh_cookies(self) -> None:
        # NSE's API rejects requests without cookies picked up from a normal page load first.
        self._session.get(NSE_HOME_URL, timeout=10)
        self._cookies_fetched_at = time.time()

    def _ensure_fresh_cookies(self) -> None:
        stale = (
            self._cookies_fetched_at is None
            or (time.time() - self._cookies_fetched_at) > self._cookie_refresh_seconds
        )
        if stale:
            self._refresh_cookies()

    @with_retry(attempts=3, base_delay=2.0)
    def _get_quote(self, nse_symbol: str) -> dict:
        self._ensure_fresh_cookies()
        resp = self._session.get(NSE_QUOTE_URL, params={"symbol": nse_symbol}, timeout=10)
        if resp.status_code in (401, 403):
            self._refresh_cookies()
            resp = self._session.get(NSE_QUOTE_URL, params={"symbol": nse_symbol}, timeout=10)
        resp.raise_for_status()
        return resp.json()

    def get_ltp(self, nse_symbol: str) -> float:
        data = self._get_quote(nse_symbol)
        try:
            return float(data["priceInfo"]["lastPrice"])
        except (KeyError, TypeError) as exc:
            raise RuntimeError(f"Unexpected NSE quote payload for {nse_symbol}: {data}") from exc

    def close(self) -> None:
        self._session.close()
