"""Load and resample the downloaded Binance candles."""
import pandas as pd
from core.paths import DATA

EPOCH = pd.Timestamp("1970-01-01", tz="UTC")


def load(tf: str) -> pd.DataFrame:
    """tf = '1h' | '4h' | '1d' | '5m' -> OHLCV DataFrame indexed by UTC time."""
    return pd.read_csv(DATA / f"BTCUSDT_{tf}.csv", index_col="time", parse_dates=True)


def resample(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    """Aggregate candles, e.g. 5m -> '15min' / '60min' / '240min' (same OHLC as native candles)."""
    return df.resample(rule, label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna()


def epoch_s(idx) -> "np.ndarray":
    """DatetimeIndex -> int seconds since epoch (independent of pandas time resolution)."""
    return ((idx - EPOCH) // pd.Timedelta(seconds=1)).to_numpy()
