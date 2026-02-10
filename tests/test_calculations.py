import datetime as dt

from src.etf_arb_monitor import (
    ETFConfig,
    Snapshot,
    apply_fee_drag,
    indicative_nav,
    signal,
    spread_bps,
)


def test_apply_fee_drag_reduces_value():
    value = 100.0
    out = apply_fee_drag(value, annual_fee_bps=100.0, interval_seconds=3600)
    assert out < value


def test_indicative_nav_for_gold_and_silver():
    snap = Snapshot(
        ts=dt.datetime(2026, 1, 1),
        usd_inr=80.0,
        gold_oz_inr=200_000.0,
        silver_oz_inr=2_500.0,
        etf_prices={},
    )
    gold_cfg = ETFConfig(symbol="NIPPOGOLD.NS", metal="gold", ounces_per_unit=0.001)
    silver_cfg = ETFConfig(symbol="NIPPOSILVR.NS", metal="silver", ounces_per_unit=0.1)

    gold_nav = indicative_nav(gold_cfg, snap, annual_fee_bps=0.0, interval_seconds=30)
    silver_nav = indicative_nav(silver_cfg, snap, annual_fee_bps=0.0, interval_seconds=30)

    assert gold_nav == 200.0
    assert silver_nav == 250.0


def test_spread_bps_and_signal():
    bps = spread_bps(market_price=102, fair_value=100)
    assert round(bps, 2) == 200.0
    assert signal(bps, threshold_bps=50) == "SELL_ETF_BUY_BASKET"
    assert signal(-bps, threshold_bps=50) == "BUY_ETF_SELL_BASKET"
    assert signal(10, threshold_bps=50) == "NO_ACTION"
