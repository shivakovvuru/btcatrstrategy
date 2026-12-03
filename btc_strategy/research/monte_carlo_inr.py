"""Monte Carlo of the INR trade results: resample trade R-multiples, compound at a fixed risk %."""
import json
import numpy as np
from core.paths import CANDIDATES
from core.engine_inr import simulate

if __name__ == "__main__":
    c = json.load(open(CANDIDATES))["cands"]
    rng = np.random.default_rng(7)
    for key in ["ATR_fixed", "ATR_swing", "ATR_t500"]:
        for risk in [1.0, 2.0]:
            t, _ = simulate(c[key], daily_risk=risk)
            R = t.R.values
            dds, rets = [], []
            for _ in range(5000):
                eq = np.r_[1.0, np.cumprod(1 + risk / 100 * rng.choice(R, size=len(R), replace=True))]
                dds.append((eq / np.maximum.accumulate(eq) - 1).min() * 100)
                rets.append((eq[-1] - 1) * 100)
            print(f"{key:10} risk {risk}%: backtest ret {t.pnl.sum() / 500:.1f}% | MC median ret {np.median(rets):.0f}%  "
                  f"5th pct {np.percentile(rets, 5):.0f}%  P(loss) {np.mean(np.array(rets) < 0) * 100:.0f}%  "
                  f"median DD {np.median(dds):.1f}%  1-in-20 DD {np.percentile(dds, 5):.1f}%")
