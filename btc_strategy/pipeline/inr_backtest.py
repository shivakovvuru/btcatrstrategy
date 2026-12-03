"""Step 2: INR backtest with the fixed 1:3 exit for every stop size.
Writes results/inr/candidates.json (fixed-exit trades) and results/inr/trades_inr_300pts.csv."""
import json
import pandas as pd
from core.config import START, END, PARAMS, RR, SLIP, VARIANTS
from core.paths import CANDIDATES, RESULTS_INR
from core.data import load
from core.signals import sig_breakout
from core.engine_inr import candidates, simulate, summary

if __name__ == "__main__":
    df4 = load("4h")
    m5 = load("5m")
    L, S, atr_sd = sig_breakout(df4, **PARAMS)
    allc = {f"{v}_fixed": candidates(df4, m5, L, S, atr_sd, v) for v in VARIANTS}
    last = m5.iloc[-1]
    w = m5.loc[START:]
    meta = dict(generated=str(pd.Timestamp.now(tz="UTC").round("s")),
                window=f"{START.date()} to {(END - pd.Timedelta(days=1)).date()}",
                last_price=float(last.close), last_time=str(m5.index[-1]),
                bh_ret_pct=round((w.close.iloc[-1] / w.open.iloc[0] - 1) * 100, 1),
                slip=SLIP, rr=RR, params=PARAMS)
    json.dump(dict(meta=meta, cands=allc), open(CANDIDATES, "w"), separators=(",", ":"))

    pd.set_option("display.width", 220)
    rows = []
    for v in VARIANTS:
        t, eq = simulate(allc[f"{v}_fixed"])
        rows.append(dict(SL=v, candidates=len(allc[f"{v}_fixed"]), **summary(t, 50_000)))
        if v == "300":
            t.to_csv(RESULTS_INR / "trades_inr_300pts.csv", index=False)
    print(pd.DataFrame(rows).to_string(index=False))
    print("wrote", CANDIDATES)
