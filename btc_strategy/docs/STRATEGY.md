# BTC 4H Trend Breakout: Fixed 1:3 Risk-Reward

**Instrument:** BTCUSDT (spot or perpetual) | **Timeframe:** 4-hour | **Direction:** long and short | **R:R:** 1 : 3 on every trade
**Backtest:** 2024-12-01 → 2026-11-30 (2 years), Binance public API candles, $10,000 start, 1% risk per trade

---

## 1. Rules

### Indicators (all on 4H candles)
| Indicator | Setting |
|---|---|
| Trend filter | EMA(200) of close |
| Breakout channel | Highest high / lowest low of the **previous 40 candles** (current candle excluded) |
| Trend strength | ADX(14) ≥ 20 |
| Volatility | ATR(14), Wilder smoothing |

### Entry (evaluated only at the **close** of a 4H candle: 00, 04, 08, 12, 16, 20 UTC)
| | LONG | SHORT |
|---|---|---|
| 1 | Close > highest high of previous 40 candles | Close < lowest low of previous 40 candles |
| 2 | Close > EMA(200) | Close < EMA(200) |
| 3 | ADX(14) ≥ 20 | ADX(14) ≥ 20 |
| Order | Market order at the **open of the next candle** | same |

All three conditions must be true. Take a signal only if **no position is open** (one trade at a time).

### Stop loss
`Stop distance (D) = 2 × ATR(14)` measured on the signal candle.
- LONG: Stop = Entry − D
- SHORT: Stop = Entry + D

Fixed at entry. Never widen it. No trailing.

### Take profit (this creates the 1:3)
`Target = Entry ± 3 × D` (that is 6 × ATR(14)), a limit order placed together with the stop.
- LONG: Target = Entry + 3D
- SHORT: Target = Entry − 3D

### Exit
Only two exits: stop or target. Place both as a bracket (OCO) order immediately after entry. There is no discretionary exit. After an exit, wait for the next fresh signal.

---

## 2. Position sizing (1 lot = 0.001 BTC)

```
Risk $        = Equity × Risk%                (Risk% = 1%)
Risk per lot  = D × 0.001                     (D in USD)
Lots          = floor( Risk $ / Risk per lot )
Quantity      = Lots × 0.001 BTC
```
Recalculate with current equity before every trade (compounding). Round **down**.
Safety cap: notional (Lots × 0.001 × Entry) must be ≤ 3 × equity. The strategy never came close (max 0.76×, typical 0.4×), so no leverage is needed.

### Worked example from the backtest (SHORT, 2025-02-25)
- Equity ≈ $9,780, risk 1% = **$97.80**
- Entry 91,534.57, D = 2,274.35, stop 93,808.92, target 84,711.53
- Risk per lot = 2,274.35 × 0.001 = $2.274 → Lots = floor(97.80 / 2.274) = **43 lots (0.043 BTC)**
- Result: target hit, **+$290** (≈ +3R)

### Sizing table (risk 1%, BTC ≈ $59,700, typical D ≈ $1,560 = 2.6% of price → $1.56 risk per lot)
| Capital | Risk $ | Lots | BTC qty | Notional | Notional / equity |
|---|---|---|---|---|---|
| $1,000 | $10 | 6 | 0.006 | $358 | 0.36× |
| $5,000 | $50 | 32 | 0.032 | $1,910 | 0.38× |
| $10,000 | $100 | 64 | 0.064 | $3,821 | 0.38× |
| $25,000 | $250 | 160 | 0.160 | $9,552 | 0.38× |
| $50,000 | $500 | 320 | 0.320 | $19,104 | 0.38× |

Backtest lots ranged from 21 to 127 on $10k. With under ~$1,000, lot rounding distorts the risk; use $2,000+ if possible.

---

## 3. Risk management

**Tested in the backtest**
- 1% of equity risked per trade, one position at a time.
- Fixed 1:3 bracket orders, no averaging down, no moving stops.
- Fees 0.04% + slippage 0.02% per side.

**Recommended overlays (NOT backtested; treat as guard-rails)**
- Daily loss limit: stop trading for the day after −2% equity.
- Drawdown step-down: drop risk to 0.5% when equity is 8% below its peak. Return to 1% on a new equity high.
- Hard stop: pause the strategy and review at −15% from peak. The Monte Carlo median worst drawdown is −10.8%, so −15% is a worse-than-typical event.
- Do not raise risk above 1% without accepting roughly 2× the drawdown (see below).

---

## 4. Backtest results (4H, 1% risk, $10,000)

| Metric | Value |
|---|---|
| Trades | 73 (35 long, 38 short) |
| Win rate | 31.5% (23 wins / 50 losses) |
| Avg win / avg loss | **+2.97R / −1.04R** (realized ≈ 2.85 : 1 after costs) |
| Expectancy | +0.22R per trade |
| Profit factor | 1.30 |
| Net profit | **+$1,598 (+16.0%)**, ≈ 7.7%/yr |
| Max drawdown | −6.9% |
| Longest losing streak | 6 trades |
| Avg hold | 3.5 days |
| Profitable months | 13 of 24 (best +$653, worst −$477) |
| Buy & hold, same period | **−38.1%**, max drawdown −54.8% |

**Both years positive:** year 1 +6.1% (36 trades, PF 1.24), year 2 +9.1% (37 trades, PF 1.34). Longs +7.0%, shorts +8.3%.

**Cost stress:** with 2× fees/slippage, +12.6%. With 3×, +6.7% (profit factor 1.12).

**Risk scaling:** 0.5% risk → +8.0%, DD −3.3%. 1% → +16.0%, DD −6.9%. 2% → +31.1%, DD −13.8%.

**Monte Carlo** (5,000 reshuffles of the 73 trade results, 1% risk):
| | |
|---|---|
| Median 2-year return | +16% |
| 5th – 95th percentile | −12% to +53% |
| Median worst drawdown | −10.8% |
| 95th-percentile worst drawdown | −20.1% |
| Chance of a losing 2 years | ≈ 20% |

**Parameter robustness:** 26 of 27 neighbouring settings (breakout 30/40/50, EMA 150/200/250, ATR stop 1.75/2.0/2.5) were profitable. The chosen settings are the center of that zone, not the best row.

---

## 5. Honest caveats

1. **The edge is small and not statistically proven.** Expectancy +0.22R over 73 trades has a t-statistic of about 1. Expect long flat or losing stretches. In this test, equity was below the start for the first ~10 months.
2. **Parameters were chosen on the same 2 years** as the test. I limited this by reporting each year separately and favoring a stable parameter zone, but this is not true out-of-sample. Paper trade for 1–2 months before real money.
3. **Low win rate by design (~31%).** About 2 of 3 trades lose and streaks of 6+ losses occur. Break-even win rate for 1:3 is 25%, so the margin is thin.
4. **Fill assumptions:** when a candle touched both stop and target, the stop was assumed to fill first (pessimistic). Real fills on volatile candles can be worse than the stop price (gaps, slippage).
5. **Daily and 1H timeframes were tested and rejected.** 1H was near break-even after costs. Daily was profitable but had only 16–19 trades, too few to trust. 4H was the only timeframe with enough trades and a positive result in both years.
6. This is a backtest, not financial advice. Crypto can gap beyond stops.

---

## 6. Pre-trade checklist
1. 4H candle just closed? Check the 3 entry conditions.
2. Compute D = 2 × ATR(14). Compute Lots = floor(1% × equity / (D × 0.001)).
3. Enter at next open. Immediately attach stop (Entry ∓ D) and target (Entry ± 3D).
4. Verify target distance = 3 × stop distance.
5. Walk away. Next signal only after the trade closes.

Reproduce (from the `btc_strategy/` folder): `python run.py data`, then `python -m research.usd_grid`, `python -m research.usd_robustness` and `python -m research.usd_final_backtest`. Outputs, including the trade log `trades.csv` and `equity_curve.png`, are written to `results/usd/`.
