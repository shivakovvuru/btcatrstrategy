"""Signal logic, identical to the backtested strategy (btc_strategy/core/signals.py).

On the CLOSE of a 4H candle:
  LONG  if close > highest high of the previous 40 candles, close > EMA(200), ADX(14) >= 20
  SHORT if close < lowest low  of the previous 40 candles, close < EMA(200), ADX(14) >= 20
Stop distance = 2 x ATR(14) of that candle; target = 3 x stop distance.
"""
import numpy as np
import pandas as pd

TF_SEC = 4 * 3600


def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def atr(df, n=14):
    pc = df["close"].shift(1)
    tr = pd.concat([df.high - df.low, (df.high - pc).abs(), (df.low - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def adx(df, n=14):
    up = df.high.diff()
    dn = -df.low.diff()
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    mdm = np.where((dn > up) & (dn > 0), dn, 0.0)
    a = atr(df, n)
    pdi = 100 * pd.Series(pdm, index=df.index).ewm(alpha=1 / n, adjust=False).mean() / a
    mdi = 100 * pd.Series(mdm, index=df.index).ewm(alpha=1 / n, adjust=False).mean() / a
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi)
    return dx.ewm(alpha=1 / n, adjust=False).mean()


def compute(df, p):
    """df: closed candles with open/high/low/close (any index). Returns a DataFrame of indicators + signals."""
    c = df.close
    out = pd.DataFrame(index=df.index)
    out["close"] = c
    out["hh"] = df.high.rolling(p["lookback"]).max().shift(1)
    out["ll"] = df.low.rolling(p["lookback"]).min().shift(1)
    out["ema"] = ema(c, p["ema_len"])
    out["atr"] = atr(df, p["atr_len"])
    out["adx"] = adx(df, p["adx_len"])
    out["long"] = ((c > out.hh) & (c > out.ema) & (out.adx >= p["adx_min"])).fillna(False)
    out["short"] = ((c < out.ll) & (c < out.ema) & (out.adx >= p["adx_min"])).fillna(False)
    out["stop_dist"] = out.atr * p["atr_mult"]
    return out


def latest_signal(df, p):
    """Evaluate the LAST row of df (must be a closed candle)."""
    if len(df) < max(p["ema_len"], p["lookback"]) + 50:
        raise ValueError(f"need more candles for warm-up (have {len(df)})")
    r = compute(df, p).iloc[-1]
    side = 1 if r.long else -1 if r.short else 0
    close = float(r.close)
    return dict(
        candle_time=int(df["time"].iloc[-1]) if "time" in df else None,
        close=close, ema=float(r.ema), atr=float(r.atr), adx=float(r.adx),
        hh=float(r.hh), ll=float(r.ll), stop_dist=float(r.stop_dist), side=side,
        signal="LONG" if side == 1 else "SHORT" if side == -1 else "NONE",
        checks=dict(
            long_breakout=bool(close > r.hh), long_trend=bool(close > r.ema),
            short_breakout=bool(close < r.ll), short_trend=bool(close < r.ema),
            adx_ok=bool(r.adx >= p["adx_min"]),
        ),
    )


def candles_to_df(rows):
    """Delta /v2/history/candles rows -> sorted DataFrame with time (candle start, seconds)."""
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df = df[["time", "open", "high", "low", "close", "volume"]].astype(
        {"time": "int64", "open": float, "high": float, "low": float, "close": float, "volume": float})
    return df.drop_duplicates("time").sort_values("time").reset_index(drop=True)


def last_closed_close_ts(now):
    """Close time (= open time of the current candle) of the most recent closed 4H candle (UTC aligned)."""
    return int(now // TF_SEC * TF_SEC)
