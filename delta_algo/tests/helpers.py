"""Shared test helpers: locate the sibling btc_strategy project (backtest + Binance candles)."""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
BT = ROOT.parent / "btc_strategy"          # the research / backtest project
HAVE_BT = (BT / "data" / "BTCUSDT_4h.csv").exists() and (BT / "results" / "inr" / "candidates.json").exists()

DEFAULTS = dict(symbol="BTCUSD", capital_inr=50000.0, daily_risk_pct=2.0, max_losses_per_day=1, fx=85.0,
                fee_pct=0.059, slippage_pct=0.02, leverage=10, max_notional_x=20.0, include_costs=True,
                compounding=True, cap_to_wallet=True, stop_trigger="last_traded_price", entry_delay_sec=20,
                max_entry_age_min=30, monitor_sec=20)


def binance(tf):
    df = pd.read_csv(BT / "data" / f"BTCUSDT_{tf}.csv", parse_dates=["time"])
    df["time"] = (df.time - pd.Timestamp("1970-01-01", tz="UTC")) // pd.Timedelta(seconds=1)
    return df.reset_index(drop=True)


def backtest_module():
    if str(BT) not in sys.path:
        sys.path.insert(0, str(BT))
    from core import engine_inr, signals, config   # noqa: E402
    return engine_inr, signals, config


def backtest_candidates(key="ATR_fixed"):
    with open(BT / "results" / "inr" / "candidates.json", encoding="utf-8") as f:
        return json.load(f)["cands"][key]
