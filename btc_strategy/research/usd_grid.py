"""USD research: grid across timeframes (1h/4h/1d) and strategy families. Prints Y1 / Y2 / full results.
Writes results/usd/research_results.csv."""
import itertools
import numpy as np
import pandas as pd
from core.config import USD_START as START, USD_MID as MID, USD_END as END
from core.paths import RESULTS_USD
from core.data import load
from core.signals import sig_breakout, sig_pullback
from core.engine_usd import Config, backtest, stats


def run(df, sig, cfg, label):
    L, S, sd = sig
    out = {}
    for name, (s, e) in dict(Y1=(START, MID), Y2=(MID, END), ALL=(START, END)).items():
        tr, _ = backtest(df, L, S, sd, cfg, s, e)
        out[name] = stats(tr, cfg, label)
    return out


if __name__ == "__main__":
    cfg = Config()
    rows = []
    for tf in ["1h", "4h", "1d"]:
        df = load(tf)
        for look, ema_n, am, adx_min in itertools.product([20, 40, 60], [100, 200], [1.5, 2.0, 3.0], [0, 20]):
            res = run(df, sig_breakout(df, look, ema_n, am, adx_min), cfg, f"BRK {tf} look={look} ema={ema_n} atr={am} adx>={adx_min}")
            rows.append((tf, "BRK", res))
        for (f, s), am in itertools.product([(21, 50), (20, 100), (50, 200)], [1.0, 1.5, 2.0]):
            res = run(df, sig_pullback(df, f, s, am), cfg, f"PB  {tf} ema={f}/{s} atr={am}")
            rows.append((tf, "PB", res))

    recs = []
    for tf, fam, r in rows:
        a = r["ALL"]
        if a.get("trades", 0) < 15:
            continue
        recs.append(dict(label=a["label"], n=a["trades"], wr=a["win_rate"], pf=a["profit_factor"],
                         expR=a["expectancy_R"], ret=a["ret_pct"], dd=a["max_dd_pct"],
                         y1_ret=r["Y1"].get("ret_pct", np.nan), y2_ret=r["Y2"].get("ret_pct", np.nan),
                         y1_n=r["Y1"].get("trades", 0), y2_n=r["Y2"].get("trades", 0),
                         y1_exp=r["Y1"].get("expectancy_R", np.nan), y2_exp=r["Y2"].get("expectancy_R", np.nan)))
    R = pd.DataFrame(recs)
    pd.set_option("display.width", 250, "display.max_colwidth", 60, "display.max_rows", 200)
    print("Total configs:", len(R))
    both = R[(R.y1_exp > 0) & (R.y2_exp > 0)].sort_values("expR", ascending=False)
    print("\nPositive expectancy in BOTH years:", len(both))
    print(both.head(25).round(2).to_string(index=False))
    print("\nTop 10 by overall expectancy (any):")
    print(R.sort_values("expR", ascending=False).head(10).round(2).to_string(index=False))
    R.to_csv(RESULTS_USD / "research_results.csv", index=False)
