from __future__ import annotations

from typing import Dict, List

from src.market_data import with_retry

SCRIP_MASTER_URL = "https://images.dhan.co/api-data/api-scrip-master.csv"
LTP_URL = "https://api.dhan.co/v2/marketfeed/ltp"


class DhanLiveFeed:
    """Polls Dhan's REST LTP endpoint for near-real-time quotes.

    Free (no data subscription) - needs a free Dhan trading account.
    No login flow to build: generate client_id/access_token yourself from
    Dhan's web platform (DhanHQ > API access) and put them in config -
    Dhan doesn't use an OAuth redirect dance like Kite/Upstox. Uses plain
    `requests`, no extra SDK dependency.

    Unverified: built from Dhan's published API docs, not tested against
    a real account (no Dhan credentials available while building this).
    The scrip-master column names and LTP response shape in particular
    should be double-checked the first time you run this for real.
    """

    def __init__(
        self,
        client_id: str,
        access_token: str,
        tradingsymbols: List[str],
        exchange_segment: str = "NSE_EQ",
    ) -> None:
        import csv
        import io

        import requests

        self._exchange_segment = exchange_segment
        self._session = requests.Session()
        self._session.headers.update(
            {"access-token": access_token, "client-id": client_id, "Content-Type": "application/json", "Accept": "application/json"}
        )

        resp = requests.get(SCRIP_MASTER_URL, timeout=30)
        resp.raise_for_status()
        reader = csv.DictReader(io.StringIO(resp.text))

        symbol_to_id: Dict[str, str] = {}
        for row in reader:
            if row.get("SEM_TRADING_SYMBOL") in tradingsymbols and row.get("SEM_EXM_EXCH_ID") == "NSE":
                symbol_to_id[row["SEM_TRADING_SYMBOL"]] = row["SEM_SMST_SECURITY_ID"]

        missing = set(tradingsymbols) - set(symbol_to_id)
        if missing:
            raise RuntimeError(
                f"Tradingsymbols not found in Dhan scrip master: {sorted(missing)}. "
                "Set SchemeConfig.nse_symbol to the correct value, or the scrip master's "
                "column names may have changed - check SCRIP_MASTER_URL's current columns."
            )

        self._symbol_to_id = symbol_to_id

    @with_retry(attempts=3, base_delay=2.0)
    def get_ltp(self, tradingsymbol: str) -> float:
        security_id = self._symbol_to_id[tradingsymbol]
        resp = self._session.post(
            LTP_URL, json={self._exchange_segment: [int(security_id)]}, timeout=10
        )
        resp.raise_for_status()
        payload = resp.json()
        try:
            segment_data = payload["data"][self._exchange_segment]
            entry = segment_data.get(str(security_id)) or next(iter(segment_data.values()))
            return float(entry["last_price"])
        except (KeyError, TypeError, StopIteration) as exc:
            raise RuntimeError(f"Unexpected Dhan LTP payload for {tradingsymbol}: {payload}") from exc

    def close(self) -> None:
        self._session.close()
