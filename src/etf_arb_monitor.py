from __future__ import annotations

import argparse
import datetime as dt
import time
from dataclasses import dataclass
from typing import Dict, Iterable



@dataclass(frozen=True)
class ETFConfig:
    symbol: str
    metal: str  # "gold" or "silver"
    ounces_per_unit: float


@dataclass(frozen=True)
class Snapshot:
    ts: dt.datetime
    usd_inr: float
    gold_oz_inr: float
    silver_oz_inr: float
    etf_prices: Dict[str, float]


def last_trade_price(ticker: str) -> float:
    """Fetch latest close/last price using Yahoo Finance history fallback."""
    import yfinance as yf

    data = yf.Ticker(ticker).history(period="1d", interval="1m")
    if data.empty:
        raise RuntimeError(f"No data found for {ticker}")
    return float(data["Close"].dropna().iloc[-1])


def fetch_snapshot(etf_symbols: Iterable[str]) -> Snapshot:
    usd_inr = last_trade_price("INR=X")
    gold_usd_oz = last_trade_price("GC=F")
    silver_usd_oz = last_trade_price("SI=F")

    etf_prices = {symbol: last_trade_price(symbol) for symbol in etf_symbols}

    now = dt.datetime.now()
    return Snapshot(
        ts=now,
        usd_inr=usd_inr,
        gold_oz_inr=gold_usd_oz * usd_inr,
        silver_oz_inr=silver_usd_oz * usd_inr,
        etf_prices=etf_prices,
    )


def apply_fee_drag(value: float, annual_fee_bps: float, interval_seconds: int) -> float:
    """Apply fee drag for one monitoring interval."""
    per_second_bps = annual_fee_bps / (365 * 24 * 3600)
    interval_bps = per_second_bps * interval_seconds
    return value * (1 - interval_bps / 10_000)


def indicative_nav(config: ETFConfig, snapshot: Snapshot, annual_fee_bps: float, interval_seconds: int) -> float:
    if config.metal == "gold":
        gross = snapshot.gold_oz_inr * config.ounces_per_unit
    elif config.metal == "silver":
        gross = snapshot.silver_oz_inr * config.ounces_per_unit
    else:
        raise ValueError(f"Unsupported metal: {config.metal}")

    return apply_fee_drag(gross, annual_fee_bps=annual_fee_bps, interval_seconds=interval_seconds)


def spread_bps(market_price: float, fair_value: float) -> float:
    return (market_price - fair_value) / fair_value * 10_000


def signal(spread: float, threshold_bps: float) -> str:
    if spread > threshold_bps:
        return "SELL_ETF_BUY_BASKET"
    if spread < -threshold_bps:
        return "BUY_ETF_SELL_BASKET"
    return "NO_ACTION"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Monitor Nippon Gold/Silver ETF arbitrage opportunities")
    parser.add_argument("--interval", type=int, default=30, help="Polling interval in seconds")
    parser.add_argument("--threshold-bps", type=float, default=40.0, help="Signal threshold in basis points")
    parser.add_argument("--symbols", nargs="*", default=["NIPPOGOLD.NS", "NIPPOSILVR.NS"])
    parser.add_argument("--units-gold", type=float, default=0.000275, help="Gold ounces per ETF unit")
    parser.add_argument("--units-silver", type=float, default=0.034, help="Silver ounces per ETF unit")
    parser.add_argument("--fee-bps-annual", type=float, default=82.0, help="Annual fee drag in bps")
    parser.add_argument("--dry-run-once", action="store_true", help="Run one snapshot then exit")
    return parser.parse_args()


def build_configs(symbols: list[str], units_gold: float, units_silver: float) -> list[ETFConfig]:
    mapping = {
        "NIPPOGOLD.NS": ETFConfig(symbol="NIPPOGOLD.NS", metal="gold", ounces_per_unit=units_gold),
        "NIPPOSILVR.NS": ETFConfig(symbol="NIPPOSILVR.NS", metal="silver", ounces_per_unit=units_silver),
    }

    configs: list[ETFConfig] = []
    for symbol in symbols:
        if symbol in mapping:
            configs.append(mapping[symbol])
        else:
            raise ValueError(f"Unsupported symbol {symbol}. Extend build_configs() for additional ETFs.")
    return configs


def print_snapshot(snapshot: Snapshot, configs: list[ETFConfig], threshold_bps: float, annual_fee_bps: float, interval: int) -> None:
    print(
        f"[{snapshot.ts:%Y-%m-%d %H:%M:%S}] "
        f"USDINR={snapshot.usd_inr:.4f} "
        f"GOLD_OZ_INR={snapshot.gold_oz_inr:.2f} "
        f"SILVER_OZ_INR={snapshot.silver_oz_inr:.2f}"
    )

    for cfg in configs:
        market = snapshot.etf_prices[cfg.symbol]
        fair = indicative_nav(cfg, snapshot, annual_fee_bps=annual_fee_bps, interval_seconds=interval)
        spr = market - fair
        spr_bps = spread_bps(market, fair)
        sig = signal(spr_bps, threshold_bps)

        print(
            f"{cfg.symbol:12} MKT={market:8.2f} "
            f"iNAV={fair:8.2f} Spread={spr:+7.2f} ({spr_bps:+7.1f} bps) SIGNAL={sig}"
        )


def main() -> None:
    args = parse_args()
    configs = build_configs(args.symbols, args.units_gold, args.units_silver)

    while True:
        try:
            snapshot = fetch_snapshot([c.symbol for c in configs])
            print_snapshot(
                snapshot,
                configs,
                threshold_bps=args.threshold_bps,
                annual_fee_bps=args.fee_bps_annual,
                interval=args.interval,
            )
        except Exception as exc:  # noqa: BLE001
            print(f"[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] ERROR: {exc}")

        if args.dry_run_once:
            break

        time.sleep(args.interval)


if __name__ == "__main__":
    main()
