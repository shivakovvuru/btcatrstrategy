"""Separate real exit differences from lot-rounding effects: rerun t500 at ₹50k and at a huge capital."""
from core.config import PARAMS
from core.data import load, resample
from core.signals import sig_breakout
from core.engine_inr import simulate, summary
from core.trailing import trail_candidates, swing_points

if __name__ == "__main__":
    df4 = load("4h")
    m5 = load("5m")
    L, S, a = sig_breakout(df4, **PARAMS)
    sw = swing_points(df4)
    frames = [("5m", m5), ("15m", resample(m5, "15min")), ("60m", resample(m5, "60min"))]
    for v in ["1500", "ATR"]:
        for tf, b in frames:
            c = trail_candidates(df4, b, L, S, a, v, "t500", sw)
            parts = []
            for cap in [50_000, 10_000_000]:
                t, _ = simulate(c, capital=cap)
                s = summary(t, cap)
                parts.append(f"cap {cap:>10,}: n={s['trades']} win={s['win_rate']} ret={s['ret_pct']}% expR={s['expectancy_R']}")
            print(f"{v:>4} t500 {tf:>3} | " + " | ".join(parts))
