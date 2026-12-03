"""Reference numbers for the TradingView indicator: same rules, exits checked on 4H candles
(what a TradingView indicator sees). Compare with the indicator's on-chart stats table."""
import pandas as pd
from core.config import PARAMS
from core.data import load, resample
from core.signals import sig_breakout
from core.engine_inr import candidates, simulate, summary

if __name__ == "__main__":
    df4 = load("4h")
    m5 = load("5m")
    L, S, atr_sd = sig_breakout(df4, **PARAMS)
    for name, bars in [("5m exits", m5), ("4H exits", resample(m5, "240min"))]:
        c = candidates(df4, bars, L, S, atr_sd, "ATR")
        for risk in [2.0, 1.0]:
            t, eq = simulate(c, daily_risk=risk)
            s = summary(t, 50_000)
            print(f"{name} risk {risk}%: trades={s['trades']} W/L={s['wins']}/{s['losses']} win={s['win_rate']}% "
                  f"net=₹{s['net_inr']:,} ({s['ret_pct']}%) maxDD={s['max_dd_pct']}% final=₹{eq:,.0f}")
        if name == "4H exits":
            t, _ = simulate(c)
            t["entry_ist"] = pd.to_datetime(t.et + 19800, unit="s")
            cols = ["entry_ist", "side", "entry", "sd", "exit", "reason", "lots", "pnl"]
            print(t[cols].tail(5).round({"entry": 1, "sd": 1, "exit": 1, "pnl": 1}).to_string(index=False))
