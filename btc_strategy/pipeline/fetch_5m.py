"""Step 1b: download 5-minute BTCUSDT candles (used to check stop / target hits). ~2 minutes.
Writes data/BTCUSDT_5m.csv."""
import pandas as pd
from core.paths import DATA
from pipeline.fetch_data import fetch

if __name__ == "__main__":
    now = pd.Timestamp.now(tz="UTC")
    start = pd.Timestamp("2024-11-25", tz="UTC")
    df = fetch("5m", int(start.timestamp() * 1000), int(now.timestamp() * 1000), pause=0.05)
    df.to_csv(DATA / "BTCUSDT_5m.csv")
    print("5m", len(df), df.index[0], "->", df.index[-1], "->", DATA / "BTCUSDT_5m.csv")
