"""Write Python reference results for several option sets; tests/parity_test.js must match them.
Writes results/tests/parity_expected.json."""
import json
import numpy as np
from core.paths import CANDIDATES, RESULTS_TESTS
from core.config import SLIP
from core.engine_inr import simulate

CASES = [
    ("300_fixed", dict(capital=50_000, daily_risk=2.0, max_losses=1, fx=85.0, fee=0.00059, max_lev=20.0, include_costs=True, compounding=True)),
    ("300_fixed", dict(capital=50_000, daily_risk=2.0, max_losses=2, fx=92.31, fee=0.00059, max_lev=20.0, include_costs=False, compounding=False)),
    ("ATR_fixed", dict(capital=50_000, daily_risk=2.0, max_losses=1, fx=85.0, fee=0.00059, max_lev=20.0, include_costs=True, compounding=True)),
    ("ATR_fixed", dict(capital=200_000, daily_risk=1.0, max_losses=1, fx=85.0, fee=0.000236, max_lev=5.0, include_costs=True, compounding=True)),
    ("1000_fixed", dict(capital=75_000, daily_risk=3.0, max_losses=3, fx=88.0, fee=0.0005, max_lev=10.0, include_costs=True, compounding=True)),
    ("ATR_t500", dict(capital=50_000, daily_risk=2.0, max_losses=1, fx=85.0, fee=0.00059, max_lev=20.0, include_costs=True, compounding=True)),
    ("ATR_swing", dict(capital=50_000, daily_risk=2.0, max_losses=1, fx=85.0, fee=0.00059, max_lev=20.0, include_costs=True, compounding=True)),
    ("300_swing", dict(capital=100_000, daily_risk=1.5, max_losses=2, fx=90.0, fee=0.00059, max_lev=20.0, include_costs=True, compounding=False)),
]

if __name__ == "__main__":
    c = json.load(open(CANDIDATES))["cands"]
    out = []
    for v, o in CASES:
        t, _ = simulate(c[v], **o)
        eq = np.r_[o["capital"], o["capital"] + t.pnl.cumsum().values]
        dd = float((eq / np.maximum.accumulate(eq) - 1).min() * 100)
        js = dict(capital=o["capital"], dailyRisk=o["daily_risk"], maxLosses=o["max_losses"], fx=o["fx"], fee=o["fee"],
                  slip=SLIP, maxLev=o["max_lev"], includeCosts=o["include_costs"], compounding=o["compounding"])
        out.append(dict(variant=v, opts=js, trades=len(t), net_inr=float(t.pnl.sum()), max_dd_pct=dd))
    json.dump(out, open(RESULTS_TESTS / "parity_expected.json", "w"), indent=1)
    print("wrote", len(out), "cases ->", RESULTS_TESTS / "parity_expected.json")
