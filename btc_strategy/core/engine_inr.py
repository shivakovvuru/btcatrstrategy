"""INR backtest engine for the 4H Trend Breakout with fixed-point or ATR stops and a daily risk limit.

Step 1 (capital independent, `candidates`): every 4H signal becomes a candidate trade. Its outcome
is simulated on finer candles (entry at next 4H open, stop first if one candle touches both).
Step 2 (capital dependent, `simulate`): walk candidates in time order, skip while a position is
open or when the IST-day loss limit is hit, size lots from INR risk, apply fees.
web/engine.js runs the same Step 2 in the browser; tests/parity_test.js checks they agree.

Candidate format: [entry_time_s, side(1|-1), entry, stop_dist, exit_price, exit_time_s, reason]
"""
import math
import numpy as np
import pandas as pd
from core.config import START, END, RR, SLIP, LOT
from core.data import epoch_s


def candidates(df4, m5, L, S, atr_sd, sl):
    """Fixed 1:3 exit. sl = '300' (points) ... or 'ATR' (use atr_sd). m5 = candles used for exits."""
    o5, h5, l5, c5 = (m5[k].to_numpy() for k in ["open", "high", "low", "close"])
    t5 = m5.index
    t5s = epoch_s(t5)
    idx4 = df4.index
    out = []
    for i in np.flatnonzero(L | S):
        if i + 1 >= len(idx4):
            continue
        et = idx4[i + 1]
        if et < START or et >= END:
            continue
        side = 1 if L[i] else -1
        sd = atr_sd[i] if sl == "ATR" else float(sl)
        if not np.isfinite(sd):
            continue
        j0 = t5.searchsorted(et)
        if j0 >= len(t5) or t5[j0] != et:
            continue
        entry = o5[j0] * (1 + side * SLIP)
        stop, target = entry - side * sd, entry + side * sd * RR
        exit_px = reason = jx = None
        j, chunk = j0, 2000
        while j < len(t5):
            hs, ls = h5[j:j + chunk], l5[j:j + chunk]
            sl_hit = (ls <= stop) if side == 1 else (hs >= stop)
            tp_hit = (hs >= target) if side == 1 else (ls <= target)
            a = np.argmax(sl_hit) if sl_hit.any() else None
            b = np.argmax(tp_hit) if tp_hit.any() else None
            if a is not None and (b is None or a <= b):   # stop wins ties
                jx, reason = j + a, "SL"
                exit_px = stop * (1 - side * SLIP)
                break
            if b is not None:
                jx, reason, exit_px = j + b, "TP", target
                break
            j += chunk
        if jx is None:
            jx, reason, exit_px = len(t5) - 1, "END", c5[-1]
        out.append([int(t5s[j0]), side, round(entry, 2), round(sd, 2),
                    round(exit_px, 2), int(t5s[jx]), reason])
    return out


def simulate(cands, capital=50_000, daily_risk=2.0, max_losses=1, fx=85.0,
             fee=0.00059, max_lev=20.0, include_costs=True, compounding=True):
    """Mirror of simulate() in web/engine.js."""
    per_trade = daily_risk / max_losses
    equity, busy_until = capital, -1
    day, day_start_eq, day_pnl, day_losses = None, capital, 0.0, 0
    trades = []
    for et, side, entry, sd, exit_px, xt, reason in cands:
        if et <= busy_until:
            continue
        d = pd.Timestamp(et + 19800, unit="s").date()   # IST = UTC+5:30
        if d != day:
            day, day_start_eq, day_pnl, day_losses = d, equity, 0.0, 0
        if day_losses >= max_losses or day_pnl <= -day_start_eq * daily_risk / 100 + 1e-9:
            continue
        base = equity if compounding else capital
        risk_inr = base * per_trade / 100
        per_lot_usd = sd * LOT + (entry * LOT * (2 * fee + SLIP) if include_costs else 0)
        lots = math.floor(risk_inr / (per_lot_usd * fx))
        lots = min(lots, math.floor(base * max_lev / (entry * LOT * fx)))
        if lots <= 0:
            continue
        q = lots * LOT
        pnl = (side * (exit_px - entry) * q - (entry + exit_px) * q * fee) * fx
        trades.append(dict(et=et, xt=xt, side=side, entry=entry, sd=sd, exit=exit_px, reason=reason,
                           lots=lots, risk_inr=risk_inr, pnl=pnl, R=pnl / risk_inr, eq_before=equity))
        equity += pnl
        day_pnl += pnl
        if pnl < 0:
            day_losses += 1
        busy_until = xt
    return pd.DataFrame(trades), equity


def summary(t, capital):
    if t.empty:
        return {}
    eq = np.r_[capital, capital + t.pnl.cumsum().values]
    dd = (eq / np.maximum.accumulate(eq) - 1).min() * 100
    w, l = t[t.pnl > 0], t[t.pnl <= 0]
    streak = best = 0
    for p in t.pnl:
        streak = streak + 1 if p <= 0 else 0
        best = max(best, streak)
    return dict(trades=len(t), wins=len(w), losses=len(l), win_rate=round(len(w) / len(t) * 100, 1),
                avg_win_R=round(w.R.mean(), 2) if len(w) else 0, avg_loss_R=round(l.R.mean(), 2) if len(l) else 0,
                expectancy_R=round(t.R.mean(), 3),
                pf=round(w.pnl.sum() / -l.pnl.sum(), 2) if len(l) else None,
                net_inr=round(t.pnl.sum()), ret_pct=round(t.pnl.sum() / capital * 100, 1),
                max_dd_pct=round(dd, 1), max_loss_streak=best, avg_lots=round(t.lots.mean(), 1),
                min_lots=int(t.lots.min()), max_lots=int(t.lots.max()),
                avg_hold_h=round(((t.xt - t.et) / 3600).mean(), 1))
