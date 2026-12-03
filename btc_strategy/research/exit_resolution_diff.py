"""Explain per-trade differences between 5m and coarser exit checks."""
import pandas as pd
from core.config import PARAMS
from core.data import load, resample
from core.signals import sig_breakout
from core.engine_inr import candidates, simulate
from core.trailing import trail_candidates, swing_points

if __name__ == "__main__":
    df4 = load("4h")
    m5 = load("5m")
    L, S, atr_sd = sig_breakout(df4, **PARAMS)
    sw = swing_points(df4)
    bars = {"5m": m5, "15m": resample(m5, "15min"), "60m": resample(m5, "60min")}
    ist = lambda s: pd.Timestamp(s + 19800, unit="s").strftime("%Y-%m-%d %H:%M")

    for v, mode in [("ATR", "t500"), ("1500", "t500"), ("ATR", "swing"), ("ATR", "fixed")]:
        c = {tf: (candidates(df4, b, L, S, atr_sd, v) if mode == "fixed" else trail_candidates(df4, b, L, S, atr_sd, v, mode, sw))
             for tf, b in bars.items()}
        taken = {tf: simulate(c[tf])[0] for tf in c}
        print(f"\n### {v} {mode}: trades taken 5m={len(taken['5m'])} 15m={len(taken['15m'])} 60m={len(taken['60m'])}")
        for tf in ["15m", "60m"]:
            a = {x[0]: x for x in c["5m"]}
            b = {x[0]: x for x in c[tf]}
            diffs = [(k, a[k], b[k]) for k in a if abs(a[k][4] - b[k][4]) > 1 or a[k][6] != b[k][6]]
            tk5, tkx = set(taken["5m"].et), set(taken[tf].et)
            print(f"  {tf}: {len(diffs)} signals with a different exit; trades only in 5m run: {len(tk5 - tkx)}, only in {tf} run: {len(tkx - tk5)}")
            for k, x5, xx in diffs[:8]:
                r5 = x5[1] * (x5[4] - x5[2]) / x5[3]
                rx = xx[1] * (xx[4] - xx[2]) / xx[3]
                flag = ("taken5" if k in tk5 else "") + (" taken" + tf if k in tkx else "")
                print(f"    entry {ist(k)} {'L' if x5[1] > 0 else 'S'}  5m: {x5[6]:5} {r5:+5.2f}R exit {ist(x5[5])}   "
                      f"{tf}: {xx[6]:5} {rx:+5.2f}R exit {ist(xx[5])}   [{flag.strip()}]")
