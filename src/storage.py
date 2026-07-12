from __future__ import annotations

import csv
import datetime as dt
from pathlib import Path

FIELDNAMES = [
    "timestamp",
    "symbol",
    "market_price",
    "inav",
    "spread",
    "spread_bps",
    "signal",
]


class SnapshotLogger:
    """Appends each monitoring tick to a CSV so it can be reviewed or backtested later."""

    def __init__(self, path: str) -> None:
        self._path = Path(path)
        is_new = not self._path.exists()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._file = self._path.open("a", newline="")
        self._writer = csv.DictWriter(self._file, fieldnames=FIELDNAMES)
        if is_new:
            self._writer.writeheader()
            self._file.flush()

    def log(
        self,
        ts: dt.datetime,
        symbol: str,
        market_price: float,
        inav: float,
        spread: float,
        spread_bps: float,
        signal: str,
    ) -> None:
        self._writer.writerow(
            {
                "timestamp": ts.isoformat(),
                "symbol": symbol,
                "market_price": market_price,
                "inav": inav,
                "spread": spread,
                "spread_bps": spread_bps,
                "signal": signal,
            }
        )
        self._file.flush()

    def close(self) -> None:
        self._file.close()

    def __enter__(self) -> "SnapshotLogger":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
