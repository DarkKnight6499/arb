from __future__ import annotations

from dataclasses import dataclass, field

from src.config import SchemeConfig
from src.market_data import fetch_history
from src.pricing import classify_signal, indicative_nav_basket, spread_bps

METAL_TICKERS = {"gold": "GC=F", "silver": "SI=F"}


@dataclass
class BacktestResult:
    symbol: str
    signal_count: int
    hit_rate: float
    avg_net_captured_bps: float
    total_net_captured_bps: float
    trades: list[dict] = field(default_factory=list)


def run_backtest(
    config: SchemeConfig,
    period: str = "6mo",
    threshold_bps: float = 40.0,
    cost_bps: float = 20.0,
    holding_days: int = 1,
) -> BacktestResult:
    """Replay the signal logic over historical daily bars.

    Important caveats (see README): this uses basket-mode iNAV, so
    results are only as good as ounces_per_unit / domestic_premium_bps
    calibration. It also simulates the AP creation/redemption spread,
    not something a retail account can execute directly intraday.
    """
    metal_ticker = METAL_TICKERS[config.metal]

    etf_hist = fetch_history(config.symbol, period=period, interval="1d")
    metal_hist = fetch_history(metal_ticker, period=period, interval="1d")
    fx_hist = fetch_history("INR=X", period=period, interval="1d")

    df = etf_hist[["Close"]].rename(columns={"Close": "etf"}).join(
        metal_hist[["Close"]].rename(columns={"Close": "metal_usd"}), how="inner"
    ).join(
        fx_hist[["Close"]].rename(columns={"Close": "usdinr"}), how="inner"
    )
    df = df.dropna()

    df["metal_oz_inr"] = df["metal_usd"] * df["usdinr"]
    df["inav"] = df["metal_oz_inr"].apply(
        lambda oz_inr: indicative_nav_basket(config, oz_inr, interval_seconds=86400)
    )
    df["spread_bps"] = [spread_bps(m, f) for m, f in zip(df["etf"], df["inav"])]
    df["signal"] = [classify_signal(s, threshold_bps) for s in df["spread_bps"]]

    trades: list[dict] = []
    rows = df.reset_index()
    for i in range(len(rows) - holding_days):
        sig = rows.loc[i, "signal"]
        if sig == "NO_ACTION":
            continue
        entry_bps = rows.loc[i, "spread_bps"]
        exit_bps = rows.loc[i + holding_days, "spread_bps"]

        if sig == "SELL_ETF_BUY_BASKET":
            captured = entry_bps - exit_bps
        else:  # BUY_ETF_SELL_BASKET
            captured = exit_bps - entry_bps

        net_captured = captured - cost_bps
        trades.append(
            {
                "entry_date": str(rows.loc[i, rows.columns[0]]),
                "signal": sig,
                "entry_bps": entry_bps,
                "exit_bps": exit_bps,
                "net_captured_bps": net_captured,
            }
        )

    if not trades:
        return BacktestResult(config.symbol, 0, 0.0, 0.0, 0.0, [])

    wins = sum(1 for t in trades if t["net_captured_bps"] > 0)
    hit_rate = wins / len(trades)
    avg_net = sum(t["net_captured_bps"] for t in trades) / len(trades)
    total_net = sum(t["net_captured_bps"] for t in trades)

    return BacktestResult(config.symbol, len(trades), hit_rate, avg_net, total_net, trades)


def print_backtest_result(result: BacktestResult) -> None:
    print(f"\n=== Backtest: {result.symbol} ===")
    if result.signal_count == 0:
        print("No signals fired over this period at this threshold.")
        return
    print(f"Signals fired:       {result.signal_count}")
    print(f"Hit rate (net>0):    {result.hit_rate:.1%}")
    print(f"Avg net captured:    {result.avg_net_captured_bps:+.1f} bps")
    print(f"Total net captured:  {result.total_net_captured_bps:+.1f} bps")
