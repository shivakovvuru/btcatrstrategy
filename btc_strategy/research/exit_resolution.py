"""Does the exit-check timeframe matter? Re-simulate all exits on 5m, 15m and 60m candles.

Entries are unchanged (4H signal, fill at next 4H open). Only the candles used to detect
stop / target / trailing hits change. Same pessimistic rule on every timeframe: if one candle
touches both the stop and the target (or 3R trigger), the stop is assumed first.
15m / 60m candles are resampled from the 5m data (identical OHLC to native candles).
Does not modify candidates.json; writes results/inr/exit_resolution_results.csv.
"""
import numpy as np
import pandas as pd
from core.config import PARAMS, VARIANTS, MODES
from core.paths import RESULTS_INR
from core.data import load, resample, epoch_s
from core.signals import sig_breakout
from core.engine_inr import candidates, simulate, summary
from core.trailing import trail_candidates, swing_points

TFS = {"5m": "5min", "15m": "15min", "60m": "60min"}


def ambiguous_count(cands, bars, rr=3.0):
    """Trades whose decisive candle touched both the initial stop and the 3R level."""
    t = epoch_s(bars.index)
    h, l = bars.high.to_numpy(), bars.low.to_numpy()
    n = 0
    for et, side, entry, sd, ex, xt, reason in cands:
        j = np.searchsorted(t, xt)
        stop, trig = entry - side * sd, entry + side * rr * sd
        both = (l[j] <= stop and h[j] >= trig) if side == 1 else (h[j] >= stop and l[j] <= trig)
        n += bool(both and reason == "SL")
    return n


if __name__ == "__main__":
    df4 = load("4h")
    m5 = load("5m")
    L, S, atr_sd = sig_breakout(df4, **PARAMS)
    sw = swing_points(df4)
    rows, cand_store = [], {}
    for tf, rule in TFS.items():
        bars = m5 if tf == "5m" else resample(m5, rule)
        for v in VARIANTS:
            for mode in MODES:
                c = candidates(df4, bars, L, S, atr_sd, v) if mode == "fixed" else \
                    trail_candidates(df4, bars, L, S, atr_sd, v, mode, sw)
                cand_store[(tf, v, mode)] = c
                t, _ = simulate(c)
                s = summary(t, 50_000)
                rows.append(dict(tf=tf, stop=v, mode=mode, n=s["trades"], win=s["win_rate"],
                                 avgW=s["avg_win_R"], expR=s["expectancy_R"], pf=s["pf"],
                                 ret=s["ret_pct"], dd=s["max_dd_pct"],
                                 both_touch_SL=ambiguous_count(c, bars) if mode == "fixed" else None))
        print("done", tf, len(bars), "bars")
    R = pd.DataFrame(rows)
    R.to_csv(RESULTS_INR / "exit_resolution_results.csv", index=False)

    pd.set_option("display.width", 250)
    for mode in MODES:
        p = R[R["mode"] == mode].pivot_table(index="stop", columns="tf", values=["win", "ret", "dd", "n"], sort=False)
        p = p.reindex(VARIANTS)
        print(f"\n=== exit mode: {mode}  (₹50,000, 2% daily risk) ===")
        print(p[["n", "win", "ret", "dd"]].round(1).to_string())
    print("\nFixed-mode candidates stopped out on a candle that ALSO touched 3R (stop-first assumption):")
    print(R[R["mode"] == "fixed"].pivot_table(index="stop", columns="tf", values="both_touch_SL", sort=False).reindex(VARIANTS).to_string())

    print("\nSignals whose outcome (SL vs TP/TRAIL) differs from 5m:")
    for v in ["300", "1000", "ATR"]:
        for mode in MODES:
            base = {x[0]: x[6] for x in cand_store[("5m", v, mode)]}
            msg = []
            for tf in ["15m", "60m"]:
                other = {x[0]: x[6] for x in cand_store[(tf, v, mode)]}
                diff = sum(1 for k in base if (base[k] == "SL") != (other.get(k) == "SL"))
                msg.append(f"{tf}: {diff}/{len(base)}")
            print(f"  {v:>5} {mode:5}  " + "  ".join(msg))
