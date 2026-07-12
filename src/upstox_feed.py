from __future__ import annotations

from typing import Dict, List

from src.market_data import with_retry

INSTRUMENT_MASTER_URL = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
LTP_URL = "https://api.upstox.com/v2/market-quote/ltp"


class UpstoxLiveFeed:
    """Polls Upstox's REST LTP endpoint for near-real-time quotes.

    Free (no data subscription like Kite Connect) - needs a free Upstox
    trading account and an access_token generated via `upstox-login`
    (expires daily, ~3:30am next day). Uses plain `requests`, no extra
    SDK dependency.

    Unverified: built from Upstox's published API docs, not tested
    against a real account (no Upstox credentials available while
    building this). The instrument-master URL and the LTP response's key
    format in particular should be double-checked the first time you run
    this for real - errors here will surface as a clear exception with
    the raw response attached rather than silently wrong prices.
    """

    def __init__(self, access_token: str, tradingsymbols: List[str], exchange_segment: str = "NSE_EQ") -> None:
        import gzip
        import json

        import requests

        self._exchange_segment = exchange_segment
        self._session = requests.Session()
        self._session.headers.update({"Authorization": f"Bearer {access_token}", "Accept": "application/json"})

        resp = requests.get(INSTRUMENT_MASTER_URL, timeout=30)
        resp.raise_for_status()
        instruments = json.loads(gzip.decompress(resp.content))

        symbol_to_key: Dict[str, str] = {}
        for inst in instruments:
            if inst.get("trading_symbol") in tradingsymbols and inst.get("segment") == exchange_segment:
                symbol_to_key[inst["trading_symbol"]] = inst["instrument_key"]

        missing = set(tradingsymbols) - set(symbol_to_key)
        if missing:
            raise RuntimeError(
                f"Tradingsymbols not found in Upstox instrument master: {sorted(missing)}. "
                "Set SchemeConfig.nse_symbol to the correct value, or the instrument master "
                "schema may have changed - check INSTRUMENT_MASTER_URL's current field names."
            )

        self._symbol_to_key = symbol_to_key

    @with_retry(attempts=3, base_delay=2.0)
    def get_ltp(self, tradingsymbol: str) -> float:
        instrument_key = self._symbol_to_key[tradingsymbol]
        resp = self._session.get(LTP_URL, params={"instrument_key": instrument_key}, timeout=10)
        resp.raise_for_status()
        payload = resp.json()
        data = payload.get("data", {})
        if not data:
            raise RuntimeError(f"Empty Upstox LTP response for {tradingsymbol}: {payload}")
        entry = next(iter(data.values()))
        try:
            return float(entry["last_price"])
        except (KeyError, TypeError) as exc:
            raise RuntimeError(f"Unexpected Upstox LTP payload for {tradingsymbol}: {payload}") from exc

    def close(self) -> None:
        self._session.close()
