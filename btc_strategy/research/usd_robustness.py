"""USD research: parameter robustness of the 4H breakout around the chosen settings."""
import itertools
import pandas as pd
from core.config import USD_START as START, USD_MID as MID, USD_END as END
from core.data import load
from core.signals import sig_breakout
from core.engine_usd import Config, backtest, stats

if __name__ == "__main__":
    df = load("4h")
    cfg = Config()
    rows = []
    for look, ema_n, am, adx_min in itertools.product([30, 40, 50], [150, 200, 250], [1.75, 2.0, 2.5], [20]):
        L, S, sd = sig_breakout(df, look, ema_n, am, adx_min)
        r = {}
        for k, (s, e) in dict(Y1=(START, MID), Y2=(MID, END), ALL=(START, END)).items():
            tr, _ = backtest(df, L, S, sd, cfg, s, e)
            r[k] = stats(tr, cfg)
        rows.append(dict(look=look, ema=ema_n, atr=am, n=r["ALL"]["trades"], wr=r["ALL"]["win_rate"],
                         pf=r["ALL"]["profit_factor"], expR=r["ALL"]["expectancy_R"], ret=r["ALL"]["ret_pct"],
                         dd=r["ALL"]["max_dd_pct"], y1=r["Y1"]["ret_pct"], y2=r["Y2"]["ret_pct"]))
    R = pd.DataFrame(rows)
    pd.set_option("display.width", 200)
    print(R.round(2).to_string(index=False))
    print("\nprofitable overall:", (R.ret > 0).sum(), "/", len(R), "| both years positive:", ((R.y1 > 0) & (R.y2 > 0)).sum())
    print("median expR %.3f  median PF %.2f  median ret %.1f%%" % (R.expR.median(), R.pf.median(), R.ret.median()))
