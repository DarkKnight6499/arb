import pandas as pd

import src.backtest as backtest
from src.config import SchemeConfig


def _df(dates, closes):
    return pd.DataFrame({"Close": closes}, index=pd.to_datetime(dates))


def test_run_backtest_detects_reverting_overpriced_etf(monkeypatch):
    dates = ["2026-01-01", "2026-01-02", "2026-01-03"]

    def fake_fetch_history(ticker, period, interval):
        if ticker == "NIPPOGOLD.NS":
            return _df(dates, [88.0, 80.0, 80.0])
        if ticker == "GC=F":
            return _df(dates, [100.0, 100.0, 100.0])
        if ticker == "INR=X":
            return _df(dates, [80.0, 80.0, 80.0])
        raise AssertionError(f"unexpected ticker {ticker}")

    monkeypatch.setattr(backtest, "fetch_history", fake_fetch_history)

    cfg = SchemeConfig(
        symbol="NIPPOGOLD.NS",
        metal="gold",
        amfi_name_hint="Nippon India ETF Gold BeES",
        ounces_per_unit=0.01,
        annual_fee_bps=0.0,
        domestic_premium_bps=0.0,
    )

    result = backtest.run_backtest(cfg, period="3d", threshold_bps=500.0, cost_bps=20.0, holding_days=1)

    assert result.signal_count == 1
    trade = result.trades[0]
    assert trade["signal"] == "SELL_ETF_BUY_BASKET"
    assert round(trade["entry_bps"], 1) == 1000.0
    assert round(trade["exit_bps"], 1) == 0.0
    assert round(trade["net_captured_bps"], 1) == 980.0
    assert result.hit_rate == 1.0


def test_run_backtest_no_signals_when_spread_inside_threshold(monkeypatch):
    dates = ["2026-01-01", "2026-01-02"]

    def fake_fetch_history(ticker, period, interval):
        if ticker == "NIPPOGOLD.NS":
            return _df(dates, [80.5, 80.0])
        if ticker == "GC=F":
            return _df(dates, [100.0, 100.0])
        if ticker == "INR=X":
            return _df(dates, [80.0, 80.0])
        raise AssertionError(f"unexpected ticker {ticker}")

    monkeypatch.setattr(backtest, "fetch_history", fake_fetch_history)

    cfg = SchemeConfig(
        symbol="NIPPOGOLD.NS",
        metal="gold",
        amfi_name_hint="Nippon India ETF Gold BeES",
        ounces_per_unit=0.01,
        annual_fee_bps=0.0,
        domestic_premium_bps=0.0,
    )

    result = backtest.run_backtest(cfg, period="2d", threshold_bps=500.0, cost_bps=20.0, holding_days=1)

    assert result.signal_count == 0
    assert result.trades == []
