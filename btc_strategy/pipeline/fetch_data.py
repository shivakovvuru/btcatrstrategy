"""Step 1a: download BTCUSDT 1h / 4h / 1d candles from the Binance public API (no key needed).
Covers the 2-year test window plus ~200 days of indicator warm-up. Writes data/BTCUSDT_<tf>.csv."""
import time
import requests
import pandas as pd
from core.paths import DATA

URL = "https://api.binance.com/api/v3/klines"
MS = {"5m": 300_000, "1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000}


def get(session, params, tries=8):
    """GET with exponential back-off (Binance sometimes resets connections)."""
    for k in range(tries):
        try:
            r = session.get(URL, params=params, timeout=30)
            r.raise_for_status()
            return r.json()
        except requests.RequestException as e:
            wait = 2 ** k
            print(f"retry {k + 1} in {wait}s: {e.__class__.__name__}")
            time.sleep(wait)
    raise RuntimeError("download failed after retries")


def fetch(interval: str, start_ms: int, end_ms: int, pause=0.1) -> pd.DataFrame:
    rows, cur, s = [], start_ms, requests.Session()
    while cur < end_ms:
        data = get(s, dict(symbol="BTCUSDT", interval=interval, startTime=cur, limit=1000))
        if not data:
            break
        rows += [d[:6] for d in data]
        cur = data[-1][0] + MS[interval]
        time.sleep(pause)
    df = pd.DataFrame(rows, columns=["open_time", "open", "high", "low", "close", "volume"])
    df["time"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = df[c].astype(float)
    return df.drop(columns="open_time").drop_duplicates("time").set_index("time")


if __name__ == "__main__":
    now = pd.Timestamp.now(tz="UTC")
    start = now - pd.Timedelta(days=365 * 2 + 200)
    for tf in ["1h", "4h", "1d"]:
        df = fetch(tf, int(start.timestamp() * 1000), int(now.timestamp() * 1000))
        df.to_csv(DATA / f"BTCUSDT_{tf}.csv")
        print(tf, len(df), df.index[0], "->", df.index[-1], "->", DATA / f"BTCUSDT_{tf}.csv")
