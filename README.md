# Nippon AMC Gold/Silver ETF Arbitrage Monitor

This repo contains a Python CLI that monitors **Nippon India Gold ETF** and **Nippon India Silver ETF** in near real-time, estimates indicative NAV (iNAV), and flags possible arbitrage opportunities.

## What this tool does

- Pulls ETF market prices from Yahoo Finance (`NIPPOGOLD.NS`, `NIPPOSILVR.NS`).
- Pulls commodity prices from Yahoo futures (`GC=F` for gold, `SI=F` for silver).
- Converts commodity prices to INR using `INR=X` (USDINR) quote.
- Computes an indicative fair value per ETF unit using configurable metal quantity per unit.
- Prints spread (`market price - iNAV`) in rupees and basis points.
- Flags opportunities where spread exceeds a configurable threshold.

> Note: Yahoo data is generally delayed and iNAV is approximate. Use broker/exchange feeds for production trading.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run

```bash
python src/etf_arb_monitor.py --interval 30 --threshold-bps 40
```

Useful options:

- `--symbols NIPPOGOLD.NS NIPPOSILVR.NS`
- `--units-gold 0.01` (gold ounces per ETF unit)
- `--units-silver 0.1` (silver ounces per ETF unit)
- `--fee-bps-annual 82` (annual expense drag in basis points)
- `--dry-run-once` to fetch and print one snapshot then exit.

## How to calibrate properly

For best accuracy, calibrate with scheme data:

1. Get latest holdings / basket details from Nippon AMC factsheet.
2. Estimate metal quantity per unit (ounces or grams).
3. Update `--units-gold` and `--units-silver`.
4. Set expected annual drag via `--fee-bps-annual`.
5. Backtest threshold for your execution costs (brokerage, taxes, slippage).

## Example output

```text
[2026-02-10 10:15:00] USDINR=83.11 GOLD_OZ_INR=241231.56 SILVER_OZ_INR=2799.13
NIPPOGOLD.NS  MKT=66.34  iNAV=66.72  Spread=-0.38 (-57.0 bps)  SIGNAL=BUY_ETF_SELL_BASKET
NIPPOSILVR.NS MKT=95.10  iNAV=94.52  Spread=+0.58 (+61.4 bps)  SIGNAL=SELL_ETF_BUY_BASKET
```

## Disclaimer

Educational tool only, not investment advice. Live arbitrage requires robust market data, execution infrastructure, and compliance checks.
