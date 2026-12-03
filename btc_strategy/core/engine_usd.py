"""USD bar-by-bar backtest engine used by the original research (research/usd_*.py).

Rules
- Signal is computed on the CLOSE of bar i, order is filled at the OPEN of bar i+1 (no look-ahead).
- Stop and target are checked on every bar after entry using High/Low.
- If a bar touches both stop and target, the STOP is assumed to hit first (pessimistic).
- Position size = floor(equity * risk% / (stop_distance * LOT)) lots, 1 lot = 0.001 BTC.
- Notional is capped at MAX_LEVERAGE x equity.
- Costs: taker fee per side + slippage per side (applied to entry/exit prices).
"""
from dataclasses import dataclass
import numpy as np
import pandas as pd
from core.config import LOT


@dataclass
class Config:
    capital: float = 10_000.0
    risk_pct: float = 1.0          # % of equity risked per trade
    rr: float = 3.0                # reward : risk
    fee: float = 0.0004            # 0.04% per side (Binance USDT-M taker)
    slippage: float = 0.0002       # 0.02% per side
    max_leverage: float = 3.0
    max_hold_bars: int = 10_000    # time stop (bars); large = disabled
    compounding: bool = True


def lots_for(equity, entry, stop, cfg: Config):
    risk_usd = equity * cfg.risk_pct / 100
    dist = abs(entry - stop)
    if dist <= 0:
        return 0
    lots = int(risk_usd // (dist * LOT))
    max_lots = int((equity * cfg.max_leverage) // (entry * LOT))
    return max(0, min(lots, max_lots))


def backtest(df: pd.DataFrame, long_sig, short_sig, stop_dist, cfg: Config,
             start=None, end=None):
    """df: OHLC. long_sig/short_sig: bool arrays (signal on close of bar i).
    stop_dist: array of stop distance in price units at signal bar i."""
    o, h, l, c = (df[k].to_numpy() for k in ["open", "high", "low", "close"])
    idx = df.index
    n = len(df)
    lo_i = 0 if start is None else idx.searchsorted(pd.Timestamp(start, tz="UTC"))
    hi_i = n if end is None else idx.searchsorted(pd.Timestamp(end, tz="UTC"))

    equity = cfg.capital
    trades = []
    i = lo_i
    while i < hi_i - 1:
        side = 0
        if long_sig[i]:
            side = 1
        elif short_sig[i]:
            side = -1
        if side == 0 or np.isnan(stop_dist[i]):
            i += 1
            continue

        e_bar = i + 1
        entry = o[e_bar] * (1 + side * cfg.slippage)
        sd = stop_dist[i]
        stop = entry - side * sd
        target = entry + side * sd * cfg.rr
        base_equity = equity if cfg.compounding else cfg.capital
        lots = lots_for(base_equity, entry, stop, cfg)
        if lots == 0:
            i += 1
            continue
        qty = lots * LOT

        exit_px, reason, x_bar = None, None, None
        for j in range(e_bar, min(n, e_bar + cfg.max_hold_bars)):
            hit_sl = (l[j] <= stop) if side == 1 else (h[j] >= stop)
            hit_tp = (h[j] >= target) if side == 1 else (l[j] <= target)
            if hit_sl:  # stop first when both touched
                exit_px, reason, x_bar = stop, "SL", j
                break
            if hit_tp:
                exit_px, reason, x_bar = target, "TP", j
                break
            if j == hi_i - 1:
                exit_px, reason, x_bar = c[j], "END", j
                break
        if exit_px is None:  # time stop
            x_bar = min(n - 1, e_bar + cfg.max_hold_bars - 1)
            exit_px, reason = c[x_bar], "TIME"

        # slippage on exit (not on TP limit orders)
        if reason != "TP":
            exit_px = exit_px * (1 - side * cfg.slippage)
        gross = side * (exit_px - entry) * qty
        costs = (entry + exit_px) * qty * cfg.fee
        pnl = gross - costs
        risk_usd = sd * qty
        trades.append(dict(entry_time=idx[e_bar], exit_time=idx[x_bar], side="LONG" if side == 1 else "SHORT",
                           entry=entry, stop=stop, target=target, exit=exit_px, lots=lots, qty=qty,
                           risk_usd=risk_usd, pnl=pnl, R=pnl / risk_usd if risk_usd else 0.0,
                           reason=reason, equity_before=equity))
        equity += pnl
        i = x_bar + 1  # one position at a time
    return pd.DataFrame(trades), equity


def stats(tr: pd.DataFrame, cfg: Config, label=""):
    if tr.empty:
        return dict(label=label, trades=0)
    eq = cfg.capital + tr["pnl"].cumsum()
    peak = np.maximum.accumulate(np.r_[cfg.capital, eq.values])[1:]
    dd = (eq.values - peak) / peak
    wins, losses = tr[tr.pnl > 0], tr[tr.pnl <= 0]
    pf = wins.pnl.sum() / abs(losses.pnl.sum()) if len(losses) and losses.pnl.sum() != 0 else np.inf
    streak = best = 0
    for p in tr.pnl:
        streak = streak + 1 if p <= 0 else 0
        best = max(best, streak)
    return dict(label=label, trades=len(tr), win_rate=len(wins) / len(tr) * 100,
                avg_win_R=wins.R.mean() if len(wins) else 0, avg_loss_R=losses.R.mean() if len(losses) else 0,
                expectancy_R=tr.R.mean(), profit_factor=pf,
                net_pnl=tr.pnl.sum(), ret_pct=tr.pnl.sum() / cfg.capital * 100,
                max_dd_pct=dd.min() * 100, max_loss_streak=best,
                final_equity=cfg.capital + tr.pnl.sum())
