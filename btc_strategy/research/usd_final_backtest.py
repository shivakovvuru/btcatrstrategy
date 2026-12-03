"""USD research: final backtest of the 4H Trend Breakout (1:3, 1% risk, $10,000) with validations.
Writes results/usd/trades.csv, results.json and equity_curve.png."""
import json
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from core.config import USD_START as START, USD_MID as MID, USD_END as END
from core.paths import RESULTS_USD as OUT
from core.data import load
from core.signals import sig_breakout
from core.engine_usd import Config, backtest, stats

PARAMS = dict(look=40, ema_n=200, atr_mult=2.0, adx_min=20)

df = load("4h")
L, S, sd = sig_breakout(df, **PARAMS)


def run(cfg, s=START, e=END, long_only=False, short_only=False):
    l, sh = L.copy(), S.copy()
    if long_only:
        sh[:] = False
    if short_only:
        l[:] = False
    return backtest(df, l, sh, sd, cfg, s, e)


if __name__ == "__main__":
    cfg = Config(capital=10_000, risk_pct=1.0, rr=3.0)
    tr, eq_end = run(cfg)
    tr.to_csv(OUT / "trades.csv", index=False)
    res = {"ALL": stats(tr, cfg, "ALL")}
    for k, (s, e) in dict(Y1=(START, MID), Y2=(MID, END)).items():
        t, _ = run(cfg, s, e)
        res[k] = stats(t, cfg, k)
    for k, kw in dict(LONG=dict(long_only=True), SHORT=dict(short_only=True)).items():
        t, _ = run(cfg, **kw)
        res[k] = stats(t, cfg, k)

    # cost stress
    for name, c in dict(fees_x2=Config(fee=0.0008, slippage=0.0004), fees_x3=Config(fee=0.0012, slippage=0.0006)).items():
        t, _ = run(c)
        res[name] = stats(t, c, name)

    # risk variants
    for rp in [0.5, 1.0, 2.0]:
        c = Config(risk_pct=rp)
        t, _ = run(c)
        res[f"risk_{rp}"] = stats(t, c, f"risk {rp}%")

    res["exit_mix"] = tr.reason.value_counts().to_dict()
    res["avg_hold_hours"] = float(((tr.exit_time - tr.entry_time).dt.total_seconds() / 3600).mean())
    res["max_lots"] = int(tr.lots.max()); res["min_lots"] = int(tr.lots.min()); res["avg_lots"] = float(tr.lots.mean())
    res["max_notional_x_equity"] = float((tr.qty * tr.entry / tr.equity_before).max())
    res["avg_stop_pct"] = float((abs(tr.entry - tr.stop) / tr.entry).mean() * 100)

    w = df.loc[START:END]
    res["buy_hold_ret_pct"] = float((w.close.iloc[-1] / w.open.iloc[0] - 1) * 100)
    res["buy_hold_max_dd_pct"] = float((w.close / w.close.cummax() - 1).min() * 100)
    res["period"] = f"{w.index[0]} -> {w.index[-1]}"

    # Monte Carlo on R-multiples (resample trade order, 1% risk, compounding)
    rng = np.random.default_rng(7)
    R = tr.R.values
    dds, rets = [], []
    for _ in range(5000):
        seq = rng.choice(R, size=len(R), replace=True)
        eq = np.r_[1.0, np.cumprod(1 + 0.01 * seq)]
        dds.append((eq / np.maximum.accumulate(eq) - 1).min() * 100)
        rets.append((eq[-1] - 1) * 100)
    res["mc"] = dict(dd_median=float(np.median(dds)), dd_p95=float(np.percentile(dds, 5)),
                     ret_p5=float(np.percentile(rets, 5)), ret_median=float(np.median(rets)),
                     ret_p95=float(np.percentile(rets, 95)), prob_loss=float((np.array(rets) < 0).mean() * 100))

    m = tr.set_index("exit_time").pnl.resample("ME").sum()
    res["months_positive"] = int((m > 0).sum()); res["months_total"] = int(len(m))
    res["worst_month_usd"] = float(m.min()); res["best_month_usd"] = float(m.max())

    json.dump(res, open(OUT / "results.json", "w"), indent=2, default=str)

    fig, ax = plt.subplots(2, 1, figsize=(11, 7), sharex=True, gridspec_kw={"height_ratios": [3, 1]})
    eqc = cfg.capital + tr.pnl.cumsum()
    ax[0].plot(tr.exit_time, eqc, color="#1f77b4", drawstyle="steps-post")
    ax[0].axhline(cfg.capital, color="grey", ls="--", lw=0.8)
    ax[0].set_title("4H Trend Breakout, 1:3 R:R, 1% risk - equity (start $10,000)")
    ax[0].set_ylabel("Equity ($)")
    dd = (eqc / np.maximum.accumulate(eqc) - 1) * 100
    ax[1].fill_between(tr.exit_time, dd, 0, color="#d62728", alpha=0.5, step="post")
    ax[1].set_ylabel("Drawdown (%)")
    plt.tight_layout()
    plt.savefig(OUT / "equity_curve.png", dpi=110)
    print(json.dumps(res, indent=1, default=str))
