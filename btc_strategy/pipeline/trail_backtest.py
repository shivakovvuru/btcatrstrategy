"""Step 3: add the trailing-stop exit modes (t500, swing) to results/inr/candidates.json.
Run after pipeline.inr_backtest. Also writes results/inr/trail_results.csv and trade logs."""
import json
import pandas as pd
from core.config import PARAMS, VARIANTS, MODES, TRAIL_STEP, SWING_N, Y2_START
from core.paths import CANDIDATES, RESULTS_INR
from core.data import load
from core.indicators import atr
from core.signals import sig_breakout
from core.engine_inr import candidates, simulate, summary
from core.trailing import trail_candidates, swing_points

if __name__ == "__main__":
    df4 = load("4h")
    m5 = load("5m")
    L, S, atr_sd = sig_breakout(df4, **PARAMS)
    sw = swing_points(df4)
    data = json.load(open(CANDIDATES))
    cands = {}
    for v in VARIANTS:
        key = f"{v}_fixed"
        cands[key] = data["cands"][key] if key in data["cands"] else candidates(df4, m5, L, S, atr_sd, v)
        for mode in ["t500", "swing"]:
            cands[f"{v}_{mode}"] = trail_candidates(df4, m5, L, S, atr_sd, v, mode, sw)
    data["cands"] = cands
    a = atr(df4)  # last row may be a still-forming candle, so use the one before it
    data["meta"].update(trail_step=TRAIL_STEP, swing_n=SWING_N, modes=MODES, stops=VARIANTS,
                        last_atr=round(float(a.iloc[-2]), 1), last_atr_bar=str(df4.index[-2]))
    json.dump(data, open(CANDIDATES, "w"), separators=(",", ":"))

    y2 = int(Y2_START.timestamp())
    rows = []
    for v in VARIANTS:
        for mode in MODES:
            t, _ = simulate(cands[f"{v}_{mode}"])
            s = summary(t, 50_000)
            y1r = t[t.et < y2].pnl.sum() / 50_000 * 100
            t2 = t[t.et >= y2]
            y2r = t2.pnl.sum() / t2.eq_before.iloc[0] * 100 if len(t2) else 0
            rows.append(dict(stop=v, mode=mode, n=s["trades"], win=s["win_rate"], avgW=s["avg_win_R"],
                             avgL=s["avg_loss_R"], expR=s["expectancy_R"], pf=s["pf"], net=s["net_inr"],
                             ret=s["ret_pct"], dd=s["max_dd_pct"], streak=s["max_loss_streak"],
                             y1=round(y1r, 1), y2=round(y2r, 1), maxR=round(t.R.max(), 1), hold_h=s["avg_hold_h"],
                             exits=t.reason.value_counts().to_dict()))
            if mode != "fixed" and v in ("300", "ATR"):
                t.to_csv(RESULTS_INR / f"trades_inr_{v}_{mode}.csv", index=False)
    R = pd.DataFrame(rows)
    R.to_csv(RESULTS_INR / "trail_results.csv", index=False)
    pd.set_option("display.width", 260, "display.max_colwidth", 40)
    print(R.to_string(index=False))
    print("updated", CANDIDATES)
