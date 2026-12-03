"""Entry signals. Each returns (long_bool_array, short_bool_array, stop_distance_array),
evaluated on the CLOSE of each bar (the trade is filled at the next bar's open)."""
from core.indicators import ema, atr, rsi, adx


def sig_breakout(df, look, ema_n, atr_mult, adx_min=0):
    """The strategy: close beyond the previous `look`-bar high/low, with the EMA trend, ADX filter.
    Stop distance = atr_mult x ATR(14)."""
    c = df.close
    hh = df.high.rolling(look).max().shift(1)
    ll = df.low.rolling(look).min().shift(1)
    trend = ema(c, ema_n)
    a = atr(df, 14)
    ad = adx(df, 14)
    L = (c > hh) & (c > trend) & (ad >= adx_min)
    S = (c < ll) & (c < trend) & (ad >= adx_min)
    return L.fillna(False).values, S.fillna(False).values, (a * atr_mult).values


def sig_pullback(df, fast, slow, atr_mult, rsi_lo=45):
    """Alternative tested in research (rejected): EMA pullback with RSI turn."""
    c = df.close
    ef, es = ema(c, fast), ema(c, slow)
    a = atr(df, 14)
    r = rsi(c, 14)
    up = (ef > es) & (c > es)
    dn = (ef < es) & (c < es)
    touch_l = (df.low.rolling(3).min() <= ef)
    touch_s = (df.high.rolling(3).max() >= ef)
    L = up & touch_l & (c > ef) & (c > df.open) & (r.shift(1) < 50) & (r > r.shift(1))
    S = dn & touch_s & (c < ef) & (c < df.open) & (r.shift(1) > 50) & (r < r.shift(1))
    return L.fillna(False).values, S.fillna(False).values, (a * atr_mult).values
