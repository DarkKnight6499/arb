from __future__ import annotations

import threading
from typing import Dict, Iterable, List, Optional

# Optional feature: kiteconnect is only imported inside KiteLiveFeed.__init__,
# so nothing here requires it to be installed, and the rest of the tool
# (including tests) works fine without it. Requires a paid Kite Connect
# developer subscription plus a fresh access_token each trading day - see
# README "Optional: Kite live feed".


class LtpCache:
    """Thread-safe last-tick store, keyed by instrument_token then translated to symbol.

    Pure and network-free so it can be unit tested without kiteconnect installed.
    """

    def __init__(self, token_to_symbol: Dict[int, str]) -> None:
        self._token_to_symbol = token_to_symbol
        self._lock = threading.Lock()
        self._latest_ltp: Dict[str, float] = {}

    def update(self, ticks: Iterable[dict]) -> None:
        with self._lock:
            for tick in ticks:
                symbol = self._token_to_symbol.get(tick["instrument_token"])
                if symbol is not None:
                    self._latest_ltp[symbol] = tick["last_price"]

    def get(self, tradingsymbol: str) -> float:
        with self._lock:
            if tradingsymbol not in self._latest_ltp:
                raise RuntimeError(f"No Kite tick received yet for {tradingsymbol}")
            return self._latest_ltp[tradingsymbol]

    def has(self, tradingsymbol: str) -> bool:
        with self._lock:
            return tradingsymbol in self._latest_ltp


class KiteLiveFeed:
    """Streams real-time LTP for a set of NSE tradingsymbols via Kite's websocket ticker."""

    def __init__(
        self,
        api_key: str,
        access_token: str,
        tradingsymbols: List[str],
        exchange: str = "NSE",
        connect_timeout: float = 15.0,
    ) -> None:
        from kiteconnect import KiteConnect, KiteTicker

        kite = KiteConnect(api_key=api_key)
        kite.set_access_token(access_token)

        instruments = kite.instruments(exchange)
        symbol_to_token = {
            inst["tradingsymbol"]: inst["instrument_token"]
            for inst in instruments
            if inst["tradingsymbol"] in tradingsymbols
        }
        missing = set(tradingsymbols) - set(symbol_to_token)
        if missing:
            raise RuntimeError(
                f"Tradingsymbols not found on {exchange}: {sorted(missing)}. "
                "Set SchemeConfig.kite_tradingsymbol to the correct value from Kite's instrument dump."
            )

        token_to_symbol = {token: sym for sym, token in symbol_to_token.items()}
        self._cache = LtpCache(token_to_symbol)
        self._tokens = list(token_to_symbol.keys())

        self._ticker = KiteTicker(api_key, access_token)
        self._ticker.on_ticks = lambda ws, ticks: self._cache.update(ticks)
        self._ticker.on_connect = self._on_connect

        ready = threading.Event()
        self._ready = ready
        self._thread = threading.Thread(target=self._ticker.connect, kwargs={"threaded": False}, daemon=True)
        self._thread.start()

        if not ready.wait(timeout=connect_timeout):
            raise RuntimeError("Timed out connecting to Kite ticker websocket")

    def _on_connect(self, ws, response) -> None:
        ws.subscribe(self._tokens)
        ws.set_mode(ws.MODE_LTP, self._tokens)
        self._ready.set()

    def get_ltp(self, tradingsymbol: str) -> float:
        return self._cache.get(tradingsymbol)

    def close(self) -> None:
        self._ticker.close()
