"""Strategy parameters and backtest windows used by every script."""
import pandas as pd

# ---- Strategy (tested values) ----
PARAMS = dict(look=40, ema_n=200, atr_mult=2.0, adx_min=20)   # 40-bar breakout, EMA 200, 2xATR stop, ADX >= 20
RR = 3.0                    # reward : risk
LOT = 0.001                 # 1 lot = 0.001 BTC

# ---- INR backtest (pipeline/ and research/) ----
START = pd.Timestamp("2024-12-01", tz="UTC")     # first entry
END = pd.Timestamp("2026-12-01", tz="UTC")       # entries before this
Y2_START = pd.Timestamp("2025-12-01", tz="UTC")  # split for the year-by-year table
SLIP = 0.0002               # 0.02% per side on market orders (entry and stop)
VARIANTS = ["300", "200", "500", "750", "1000", "1500", "2000", "ATR"]   # stop sizes (points) + 2xATR
MODES = ["fixed", "t500", "swing"]   # exit modes: fixed 1:3, trail every 500 pts, trail 4H swings
TRAIL_STEP = 500.0
SWING_N = 2

# ---- USD research window (research/usd_*.py) ----
USD_START, USD_MID, USD_END = "2024-12-01", "2025-12-01", "2026-11-30 23:59"
