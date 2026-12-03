"""Trailing-stop exit modes (same entries and initial stop as the fixed 1:3 version).

  t500  : no fixed target. When price reaches 3R, move stop to +1R. After that, raise the stop
          500 points for every further 500-point move in your favour (stop = +1R + k x 500).
  swing : no fixed target. When price reaches 3R, move stop to +1R. After that, move the stop to
          every newly confirmed 4H swing low (long) / swing high (short), only in your favour.
          Swing = 4H candle whose low is below the 2 candles before it and not above the 2 after it,
          confirmed when the 2nd later candle closes (no look-ahead).

Conservative rules: the stop is checked before the trigger/trail update in each candle and a stop
change applies from the next candle; if one candle touches both the initial stop and the 3R
trigger, the stop wins. Output uses the same candidate format as core.engine_inr.
"""
import numpy as np
from core.config import START, END, SLIP, TRAIL_STEP, SWING_N
from core.data import epoch_s

CHUNK = 4000


def swing_points(df4, n=SWING_N):
    lo, hi = df4.low.to_numpy(), df4.high.to_numpy()
    close_t = epoch_s(df4.index) + 4 * 3600          # close time of each 4H bar
    lows, highs = [], []
    for i in range(n, len(df4) - n):
        conf = close_t[i + n]
        if lo[i] < lo[i - n:i].min() and lo[i] <= lo[i + 1:i + n + 1].min():
            lows.append((conf, lo[i]))
        if hi[i] > hi[i - n:i].max() and hi[i] >= hi[i + 1:i + n + 1].max():
            highs.append((conf, hi[i]))
    return np.array(lows), np.array(highs)


def first_hit(arr_lo, arr_hi, side, level, j):
    """Index of first bar >= j where a constant stop `level` is touched (or None)."""
    n = len(arr_lo)
    while j < n:
        seg = arr_lo[j:j + CHUNK] <= level if side == 1 else arr_hi[j:j + CHUNK] >= level
        if seg.any():
            return j + int(np.argmax(seg))
        j += CHUNK
    return None


def trail_candidates(df4, m5, L, S, atr_sd, sl, mode, swings, step=TRAIL_STEP):
    o5, h5, l5, c5 = (m5[k].to_numpy() for k in ["open", "high", "low", "close"])
    t5 = epoch_s(m5.index)
    t4 = epoch_s(df4.index)
    n5 = len(t5)
    sw_lo, sw_hi = swings
    out = []
    for i in np.flatnonzero(L | S):
        if i + 1 >= len(t4):
            continue
        et = t4[i + 1]
        if et < START.timestamp() or et >= END.timestamp():
            continue
        side = 1 if L[i] else -1
        sd = atr_sd[i] if sl == "ATR" else float(sl)
        if not np.isfinite(sd):
            continue
        j0 = int(np.searchsorted(t5, et))
        if j0 >= n5 or t5[j0] != et:
            continue
        entry = o5[j0] * (1 + side * SLIP)
        stop0, trig, lock = entry - side * sd, entry + side * 3 * sd, entry + side * sd

        # phase 1: initial stop vs 3R trigger
        jt = js = None
        j = j0
        while j < n5:
            hs, ls = h5[j:j + CHUNK], l5[j:j + CHUNK]
            a = (ls <= stop0) if side == 1 else (hs >= stop0)
            b = (hs >= trig) if side == 1 else (ls <= trig)
            ia = int(np.argmax(a)) if a.any() else None
            ib = int(np.argmax(b)) if b.any() else None
            if ia is not None and (ib is None or ia <= ib):
                js = j + ia
                break
            if ib is not None:
                jt = j + ib
                break
            j += CHUNK
        if js is not None:
            out.append([int(et), side, round(entry, 2), round(sd, 2), round(stop0 * (1 - side * SLIP), 2), int(t5[js]), "SL"])
            continue
        if jt is None:
            out.append([int(et), side, round(entry, 2), round(sd, 2), round(c5[-1], 2), int(t5[-1]), "END"])
            continue

        # phase 2: trailing, starts on the bar after the trigger bar
        exit_j = exit_lvl = None
        if mode == "t500":
            fav = h5[jt] if side == 1 else l5[jt]
            j = jt + 1
            while j < n5:
                ext = h5[j:j + CHUNK] if side == 1 else l5[j:j + CHUNK]
                prior = np.r_[fav, ext][:-1]
                run = np.maximum.accumulate(prior) if side == 1 else np.minimum.accumulate(prior)
                k = np.floor(np.maximum(0.0, side * (run - trig)) / step)
                stops = lock + side * k * step
                hit = (l5[j:j + CHUNK] <= stops) if side == 1 else (h5[j:j + CHUNK] >= stops)
                if hit.any():
                    q = int(np.argmax(hit))
                    exit_j, exit_lvl = j + q, stops[q]
                    break
                fav = max(fav, ext.max()) if side == 1 else min(fav, ext.min())
                j += CHUNK
        else:  # swing
            pts = sw_lo if side == 1 else sw_hi
            pts = pts[pts[:, 0] > t5[jt]] if len(pts) else pts
            stop = lock
            j = jt + 1
            for conf, val in list(pts) + [(None, None)]:
                jb = n5 if conf is None else int(np.searchsorted(t5, conf))
                if jb > j:
                    hit_j = first_hit(l5[:jb], h5[:jb], side, stop, j)
                    if hit_j is not None:
                        exit_j, exit_lvl = hit_j, stop
                        break
                    j = jb
                if conf is None:
                    break
                stop = max(stop, val) if side == 1 else min(stop, val)
        if exit_j is None:
            out.append([int(et), side, round(entry, 2), round(sd, 2), round(c5[-1], 2), int(t5[-1]), "END"])
        else:
            out.append([int(et), side, round(entry, 2), round(sd, 2), round(exit_lvl * (1 - side * SLIP), 2),
                        int(t5[exit_j]), "TRAIL"])
    return out
