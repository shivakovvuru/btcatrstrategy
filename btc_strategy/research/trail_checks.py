"""Sanity checks on trailing-stop results."""
import json
import numpy as np
from core.paths import CANDIDATES
from core.engine_inr import simulate

if __name__ == "__main__":
    c = json.load(open(CANDIDATES))["cands"]
    for key in ["ATR_t500", "ATR_swing", "300_t500", "300_swing"]:
        t, _ = simulate(c[key])
        tr = t[t.reason == "TRAIL"]
        gross_R = tr.side * (tr.exit - tr.entry) / tr.sd
        print(f"{key:10} TRAIL exits={len(tr)}  gross R min={gross_R.min():.2f} median={gross_R.median():.2f} max={gross_R.max():.2f} "
              f"| net R min={tr.R.min():.2f} | TRAIL exits at exactly +1R lock: {(gross_R.round(2) <= 1.0).sum()}")

    # Candidate level: share of signals that reach 3R must be equal across modes
    for v in ["ATR", "300"]:
        f = c[f"{v}_fixed"]; t5 = c[f"{v}_t500"]; sw = c[f"{v}_swing"]
        tp = sum(1 for x in f if x[6] == "TP")
        tr5 = sum(1 for x in t5 if x[6] in ("TRAIL", "END"))
        trs = sum(1 for x in sw if x[6] in ("TRAIL", "END"))
        print(f"{v}: candidates={len(f)}  reached 3R -> fixed TP={tp}  t500={tr5}  swing={trs}")

    for mode in ["t500", "swing"]:
        d = np.array([x[1] * (x[4] - x[2]) / x[3] for x in c[f"ATR_{mode}"] if x[6] == "TRAIL"])
        print(f"ATR_{mode}: gross R of trailed winners  <=1.2R: {(d <= 1.2).mean() * 100:.0f}%  1.2-3R: {((d > 1.2) & (d < 3)).mean() * 100:.0f}%  >=3R: {(d >= 3).mean() * 100:.0f}%  mean {d.mean():.2f}R")
