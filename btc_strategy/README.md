# BTC 4H Trend Breakout: INR Strategy, Backtest and Lot Calculator

This project holds a Bitcoin trend-following strategy with a fixed 1:3 risk-to-reward. It includes a 2-year backtest on Binance BTCUSDT data and a single HTML page that sizes your lots in rupees.

- **Lot size:** 1 lot = 0.001 BTC (as on Delta Exchange India).
- **Backtest window:** 1 Dec 2024 to 30 Nov 2026. Entries use 4H candles. Exits are checked on 5-minute candles.
- **Default account:** ₹50,000 capital, 2% daily risk, 1 losing trade allowed per day, ₹85 per $, 0.059% fee per side and 0.02% slippage.

**Quick start**
- **Calculator and backtest:** open `btc_strategy.html` in a browser.
- **TradingView:** use `tradingview/btc_4h_breakout.pine` (section 6a).
- **Rerun everything:** `python run.py` (section 7).

## Project structure

```
btc_strategy/
├── btc_strategy.html        ← OPEN THIS: lot calculator + live signal + backtest (built file, works offline)
├── README.md                ← this guide
├── run.py                   ← one command for every task (python run.py …)
├── requirements.txt         ← Python packages
│
├── tradingview/             ← TradingView indicator
│   └── btc_4h_breakout.pine
├── docs/
│   └── STRATEGY.md          ← original USD strategy write-up and research
│
├── core/                    ← shared Python library (used by everything below)
│   ├── config.py            ← strategy parameters, backtest dates, stop sizes, exit modes
│   ├── paths.py             ← where data and results are stored
│   ├── data.py              ← load / resample candles
│   ├── indicators.py        ← EMA, ATR, RSI, ADX
│   ├── signals.py           ← entry rules (4H breakout)
│   ├── engine_inr.py        ← INR backtest: lot sizing, fees, daily loss limit
│   ├── trailing.py          ← trailing-stop exit modes
│   └── engine_usd.py        ← USD engine for the original research
│
├── pipeline/                ← steps that produce the page (run in this order)
│   ├── fetch_data.py        ← 1. download 1h / 4h / 1d candles
│   ├── fetch_5m.py          ←    download 5-minute candles
│   ├── inr_backtest.py      ← 2. fixed 1:3 backtest for every stop size
│   ├── trail_backtest.py    ← 3. add trailing-stop modes
│   └── build_html.py        ← 4. build btc_strategy.html
│
├── web/                     ← page source
│   ├── template.html        ← layout, inputs, charts
│   └── engine.js            ← browser backtest + lot sizing (mirrors core/engine_inr.py)
│
├── research/                ← optional analysis (not needed for the page)
│   ├── usd_grid.py, usd_robustness.py, usd_final_backtest.py   ← timeframe / parameter research
│   ├── monte_carlo_inr.py   ← drawdown and return distribution
│   ├── exit_resolution*.py  ← 5m vs 15m vs 60m exit-check comparison
│   ├── pine_reference.py    ← expected TradingView indicator numbers
│   └── trail_checks.py      ← sanity checks on trailing exits
│
├── tests/                   ← checks that page, browser engine and Python agree
│   ├── parity_expected.py + parity_test.js   ← browser backtest = Python backtest
│   ├── signal_parity.js     ← browser live-signal indicators = Python indicators
│   └── render_check.py      ← opens the page in headless Edge/Chrome, checks numbers, screenshot
│
├── data/                    ← downloaded Binance candles (BTCUSDT_5m/1h/4h/1d.csv)
└── results/                 ← generated outputs
    ├── inr/                 ← candidates.json (page data), trail_results.csv, exit_resolution_results.csv, trades_inr_*.csv
    ├── usd/                 ← research_results.csv, results.json, trades.csv, equity_curve.png
    └── tests/               ← parity_expected.json, page.png (screenshot)
```

---

## 1. The strategy to use

| Item | Setting |
|---|---|
| Market / timeframe | BTCUSD perpetual, **4-hour candles** |
| Direction | Long and short |
| Stop loss | **2 × ATR(14)**, fixed at entry (currently about 1,960 points) |
| Take profit | **Fixed 3R** = 3 × stop distance (limit order) |
| Risk | **1–2% of capital per trade**, at most 1 losing trade per day |
| Positions | One at a time |

**Do not use a fixed 300-point stop or a trailing exit.** Both were tested and both did worse (see section 4).

### Entry rules (check only when a 4H candle closes)
4H candles close at 05:30, 09:30, 13:30, 17:30, 21:30 and 01:30 IST.

| # | LONG | SHORT |
|---|---|---|
| 1 | Close > highest high of the previous 40 candles | Close < lowest low of the previous 40 candles |
| 2 | Close > EMA(200) | Close < EMA(200) |
| 3 | ADX(14) ≥ 20 | ADX(14) ≥ 20 |

All three must be true and you must have no open position. Then enter at market at the open of the next 4H candle.

### Exit rules
1. Stop = entry − 2×ATR for a long, or entry + 2×ATR for a short. Use the ATR of the signal candle.
2. Target = entry + 3 × (2×ATR) for a long, or entry − 3 × (2×ATR) for a short.
3. Place both orders as a bracket (OCO) immediately after entry. Never move or widen the stop, and never exit early.

### Daily risk rule
- Risk per trade = daily risk % ÷ max losing trades per day. With the defaults that is 2% ÷ 1 = 2% = ₹1,000.
- Once you take a loss, place no new trades for the rest of that IST day.

---

## 2. Lot size calculation (step by step)

```
Step 1  Risk ₹        = Capital × Risk%                         = 50,000 × 2%            = ₹1,000
Step 2  Stop points   = 2 × ATR(14)                             = 2 × 980.7              ≈ 1,961
Step 3  Loss per lot  = Stop points × 0.001                     = 1,961 × 0.001          = $1.9610
Step 4  Costs per lot = Entry × 0.001 × (2 × fee + slippage)    = 60,486 × 0.001 × 0.138% = $0.0835
Step 5  Total per lot = (Step 3 + Step 4) × USD/INR             = $2.0445 × 85           = ₹173.78
Step 6  Lots          = floor(Risk ₹ ÷ Total per lot)           = floor(1,000 ÷ 173.78)  = 5 lots (0.005 BTC)
Step 7  Stop / Target = 60,486 − 1,961 = 58,525   /   60,486 + 5,883 = 66,369   (long)
```
- **Result:** you lose ₹869 at the stop and make ₹2,463 at the target. The net reward-to-risk after fees is 1:2.83.
- **Always round down.** Six lots would risk ₹1,043, which is over your budget.
- **Margin:** notional is ₹25,707, so at 10× leverage you need about ₹2,571 of margin. The estimated liquidation price is $54,437, well beyond the stop.
- **Include fees.** With a 300-point stop, fees and slippage are about 22% of every loss. Sizing without them makes you lose more than you planned.

---

## 3. Backtest results of the recommended strategy

₹50,000, 2×ATR stop, fixed 3R target, 1 losing trade per day:

| Metric | 2% risk (your setting) | 1% risk |
|---|---|---|
| Trades | 78 | 78 |
| Win rate | **34.6%** (27 W / 51 L) | 34.6% |
| Avg win / avg loss | +2.55R / −0.91R | +2.31R / −0.82R |
| Net profit | **+₹25,200 (+50.4%)** | +₹10,769 (+21.5%) |
| Max drawdown | −12.5% | −6.0% |
| Year 1 / Year 2 | +21.8% / +23.5% | +9.2% / +11.3% |
| Longest losing streak | 7 | 7 |
| Monte Carlo 1-in-20 drawdown | −29.5% | −14.0% |
| Monte Carlo chance of losing over 2 years | 8% | 7% |

Buy-and-hold BTC lost 37.3% over the same window.

The average win is below 3R because lots are sized so that the stop loss plus fees equals your risk. Fees then come out of the winning side too. The −0.91R average loss comes from rounding the lot count down.

**Which risk level to use:** start at **1%** while you paper trade or run the first live months. Move to 2% only if you can sit through a −30% drawdown.

---

## 4. Trailing stop test (lock +1R at 3R, then trail)

Rules tested, with the same entries and initial stop:
- **Trail 500:** no fixed target. When price reaches 3R, move the stop to +1R. After that, raise the stop by 500 points for every further 500-point move in your favour.
- **Trail swing:** no fixed target. When price reaches 3R, move the stop to +1R. After that, move it to each newly confirmed 4H swing low (long) or swing high (short). A swing counts only after the 2nd later candle has closed.

₹50,000, 2% daily risk:

| Stop | Exit | Trades | Win rate | Return | Max DD |
|---|---|---|---|---|---|
| **2×ATR** | **Fixed 3R** | 78 | **34.6%** | **+50.4%** | −12.5% |
| 2×ATR | Trail 500 | 62 | 29.0% | +19.9% | −12.3% |
| 2×ATR | Trail swing | 61 | 27.9% | +30.2% | −11.5% |
| 300 pts | Fixed 3R | 157 | 22.3% | −67.8% | −70.5% |
| 300 pts | Trail 500 | 147 | 22.4% | −67.5% | −71.5% |
| 300 pts | Trail swing | 138 | 21.0% | −68.7% | −72.4% |

**Why trailing did worse here:**
- **It doesn't help a trade reach 3R.** The same 58 of 196 signals reached 3R in every mode. Trailing only changes what happens after that point.
- **Trailed winners averaged about 3.1–3.3R** before fees, roughly the same as the fixed 3R target. A few ran to 8–13R, but 16–24% gave back to the +1R lock.
- **Trades stay open about 30% longer** (115–121 h vs 90 h). Because only one position is allowed, several later signals were skipped. That cut the trade count from 78 to 61–62 and lost some winners.
- **The 300-point stop loses with every exit.** 300 points is about 0.5% of price, while a typical 4H candle moves about 980 points. About 3 of 4 trades are stopped out before 3R.

### Does the exit-check timeframe matter? (5m vs 15m vs 60m)
Entries are the same in every run. Only the candles used to detect stop, target and trail hits change (`research/exit_resolution.py`).

| Setup (₹50k, 2%) | 5m | 15m | 60m |
|---|---|---|---|
| **2×ATR, fixed 1:3 (recommended)** | 78 trades, 34.6%, +50.4% | identical | identical |
| 2×ATR, trail swing | 61, 27.9%, +30.2% | identical | identical |
| 2×ATR, trail 500 | 62, 29.0%, +19.9% | identical | 61, 27.9%, +30.2% |
| 300 pts, fixed 1:3 | 157, 22.3%, −67.8% | identical | 156, 20.5%, −71.6% |

- **The recommended setup gives exactly the same trades** on all three timeframes. A 2×ATR stop and a 6×ATR target are never both touched inside one 60-minute candle.
- **Tight stops look worse on 60m.** More 60-minute candles touch both the stop and the target (9 trades for 300 points), and those count as losses under the stop-first rule.
- **Trail 500 looks better on 60m, but that is a data artifact.** A single trade (entry 18 Aug 2026) made +15.0R on 60m instead of +3.3R on 5m. On 60m, the retrace inside the hour that hit the 5m trailing stop can't be seen.
- **Use 5m (or 15m) as the reference.** 15m gives the same result as 5m in every setup except one trade in the 1500-point trail-500 run.

---

## 5. Using the HTML page (step by step)

1. **Open** `btc_strategy.html` in Chrome, Edge or Firefox by double-clicking it. It works offline. The live button needs internet.
2. **Enter your settings** in the left panel:
   - Capital (₹), Daily risk %, and Max losing trades per day.
   - Stop loss: choose **2 × ATR(14)** (default) or **Fixed points**.
   - USD → INR: 85 for Delta India. Use the market rate if your broker converts at market.
   - Fee per side: 0.059% for taker. Use 0.0236% if you only use maker (limit) orders.
   - Leverage used: this is only for the margin and liquidation check.
   - Leave **Include fees in lot sizing** ticked.
3. **Before each trade,** click **Fetch live price + 4H signal**. The page pulls the last 1,000 4H candles from Binance and fills in the live price and ATR. It then shows close, EMA200, ADX, the 40-bar high and low, and whether there is a LONG or SHORT signal. If there is a signal, the Long/Short side is set for you.
4. **Read the "Lot size for your next trade" panel.** It shows lots, BTC quantity, stop and target prices, loss at stop, profit at target, net R:R, margin and liquidation. The Calculation box shows every step. Check the warning banners: risk too small for one lot, margin above capital, liquidation inside the stop, or fees above 15% of the loss.
5. **Place the order** with those lots and attach the stop and target as a bracket.
6. **Run the backtest panel** (lower half):
   - Choose **Stop** and **Exit** (Fixed 1:3, Trail 500, Trail swing).
   - Every KPI, the equity curve, the year table and the trade log update with your capital, risk, FX and fee inputs.
   - The **stops × exits** grid shows return (win rate) for all 24 combinations. Click a cell to load it.
   - The trade log lists every trade in IST with entry, stop, target, exit, lots, ₹ risk, ₹ P&L, R and running equity.
7. **Test what-ifs:** change capital, risk %, FX, fees or compounding and watch the backtest recompute instantly.

The page can only backtest the stop sizes in the dropdown (200–2000 points or 2×ATR). The calculator accepts any stop.

---

## 6. Daily trading routine

1. At each 4H close (05:30, 09:30, 13:30, 17:30, 21:30, 01:30 IST), open the page and click **Fetch live price + 4H signal**.
2. If it shows **No signal**, do nothing.
3. If it shows a **LONG** or **SHORT** signal, and you have no open position and no loss yet today:
   1. Read the **Lots** figure and confirm the stop price and target price.
   2. Enter at market at the start of the new candle, then place the stop and target as a bracket.
4. Leave the trade alone until the stop or the target is hit.
5. After a loss, stop trading for the rest of that IST day.
6. Log every trade and compare your results with the backtest trade log.

---

## 6a. TradingView indicator (step by step)

The file is `tradingview/btc_4h_breakout.pine` (Pine Script v6). It draws the buy/sell signals, entry, SL and TP lines, and exit labels, shows a lot-size table, and sends alerts.

### Add it to your chart
1. Open TradingView and load **BINANCE:BTCUSDT** on the **4-hour (4h)** timeframe. This is the backtest's data. Other BTC feeds work but give slightly different levels.
2. Open **Pine Editor** at the bottom of the screen and delete the template code.
3. Copy all of `btc_4h_breakout.pine` into the editor, then click **Save** and name it "BTC 4H Breakout 1:3".
4. Click **Add to chart**.
5. Click the gear icon on the indicator and set **Risk & lot sizing**: capital ₹, daily risk %, max losing trades/day, USD→INR (85 for Delta India), fee 0.059%, and so on.

### What you see on the chart
| Marker | Meaning | What to do |
|---|---|---|
| Green **BUY** label under a candle | All 3 long conditions were true at that 4H close | Go **long at the open of the next candle** |
| Red **SELL** label above a candle | All 3 short conditions were true at that 4H close | Go **short at the open of the next candle** |
| Grey line | Entry price (next open + 0.02% slippage) | — |
| Red line + red shading | **Stop loss** = entry ∓ 2×ATR | Place the SL order here |
| Green line + green shading | **Target 1:3** = entry ± 3 × stop distance | Place the TP limit order here |
| Red **SL hit** label | Price touched the stop. Trade closed at −1R | Do nothing more. No new trades today if the daily limit is reached |
| Green **TP 1:3 hit** label | Price reached 3R. Trade closed at +3R | Wait for the next signal |
| Orange line | EMA 200 trend filter | Longs only above it, shorts only below |

Hover over a BUY/SELL label to see the estimated SL, TP and lots. The final SL and TP are set from the actual fill on the next candle, and the lines show those exact levels.

### Info table (top right)
- **Timeframe:** shows "4H ✓". If it says "Switch to 4H!", change the chart timeframe.
- **Status:** Flat, BUY/SELL (enter next open), LONG/SHORT open, or Daily limit hit.
- **Trade levels:** for an open trade, entry, SL, TP, stop points, **lots**, loss at SL and profit at TP. When flat, it shows the same numbers for a trade taken at the current price with the current 2×ATR stop.
- **Backtest since 1 Dec 2024:** trades, win rate, wins/losses, net P&L in ₹, equity, max drawdown and expectancy.

At the default inputs on BINANCE:BTCUSDT 4H, the table should show about **78 trades, 27 W / 51 L, 34.6% win rate, +₹25,200 (+50.4%), max DD −12.5%**. These are the same as the Python backtest. Checking exits on 4H candles changes nothing for the 2×ATR stop. Small differences can come from the indicator warm-up on accounts with limited chart history.
The last trades for a spot check, in IST: SHORT 24 Oct 2026 21:30 → SL; SHORT 30 Oct 05:30 → SL; SHORT 9 Nov 05:30 → TP; SHORT 13 Nov 09:30 → TP; SHORT 20 Nov 05:30 → TP.

### Alerts (phone / email / webhook)
- **Recommended: one alert with full details.** Click **Alert** (clock icon) and set Condition to *BTC 4H Breakout 1:3* → **Any alert() function call**. Choose *Once per bar*. You will get:
  - At the 4H close: `BUY signal BTCUSDT 4H | enter LONG at next candle open (≈…) | SL … | TP(1:3) … | stop … pts | N lots, risk ₹…`
  - At the next open: `ENTERED LONG … @ … | SL … | TP(1:3) … | N lots`
  - When the stop or target is hit: `STOP LOSS hit – …` or `TARGET 1:3 hit – … | P&L ₹… (R) | equity ₹…`
- **Alternative: separate alerts.** Create alerts on the fixed-text conditions *BUY signal*, *SELL signal*, *Stop loss hit* or *Target 1:3 hit*. Use *Once per bar close* for signals and *Once per bar* for SL/TP.

### Inputs you may change
- **Take signals from:** the backtest and stats start date (default 1 Dec 2024).
- **Apply daily loss limit:** after the IST day's loss limit is hit, no new entries for that day.
- **Compound:** sizes each trade on running equity. Turn it off to size on fixed capital.
- **Display options:** EMA, 40-candle channel, levels, label details, skipped-signal dots and table position.
- **Strategy settings:** lookback 40, EMA 200, ADX 20 and ATR × 2 are the tested values. Changing them gives an untested strategy.

---

## 7. Refreshing data and rerunning the backtest

Requirements: Python 3.11+ (`pip install -r requirements.txt`). Node.js is optional and only needed for the parity tests; without it those tests are skipped.
Open a terminal **in the `btc_strategy` folder** and run:

| Command | What it does | Time |
|---|---|---|
| `python run.py` | Backtest → build `btc_strategy.html` → run all tests (uses existing data) | ~1 min |
| `python run.py update` | Download fresh candles, then the same as above | ~4 min |
| `python run.py data` | Download candles only (`data/`) | ~3 min |
| `python run.py backtest` | INR backtests → `results/inr/candidates.json` | ~10 s |
| `python run.py build` | Rebuild `btc_strategy.html` only | 1 s |
| `python run.py test` | Parity tests + headless page check (screenshot in `results/tests/page.png`) | ~30 s |
| `python run.py research` | All optional research scripts (USD research, Monte Carlo, exit-timeframe checks) | ~15 min |

Each step ends with `ok` or `FAILED`, and the run finishes with `RESULT: all steps passed`.
You can also run any single script as a module, for example `python -m research.monte_carlo_inr`.

**Changing settings:** the backtest dates (`START`/`END`), strategy parameters and stop sizes are in `core/config.py`. To roll the 2-year window forward, change `START`/`END` and run `python run.py update`.
To keep the downloaded candles in another folder, set the environment variable `BTC_DATA_DIR`.

---

## 8. File map

The full folder tree is under **Project structure** at the top. The files you will use most:

| File | Purpose |
|---|---|
| `btc_strategy.html` | **The page: calculator, live signal, backtest** |
| `tradingview/btc_4h_breakout.pine` | **TradingView indicator: signals, SL/TP lines, lot table, alerts** (section 6a) |
| `run.py` | Runs every task (section 7) |
| `core/config.py` | Strategy parameters, backtest dates, stop sizes |
| `results/inr/trail_results.csv` | All stop × exit results (section 4) |
| `results/inr/exit_resolution_results.csv` | 5m vs 15m vs 60m exit-check comparison |
| `results/inr/trades_inr_*.csv` | Trade logs (the page shows every trade log too) |
| `results/usd/` | Original USD research results and equity chart |
| `docs/STRATEGY.md` | Original USD write-up of the strategy |

---

## 9. Assumptions and caveats

- **Prices:** Binance BTCUSDT spot prices stand in for Delta India BTCUSD perpetual prices. Funding payments are not included.
- **FX rate:** ₹85/$ is the fixed rate reported by PerpScale (a third-party calculator) for Delta India. The market rate was ₹92.31 on 30 Nov 2026. Check the rate in your own account.
- **Fees:** 0.05% taker + 18% GST = 0.059% per side, from Delta's published fees. Confirm the current rate in your account.
- **Fills:** if one 5-minute candle touched both the stop and the target (or trail trigger), the stop was assumed to fill first. In real trading, stops can fill worse than the stop price.
- **Not out-of-sample:** the parameters (40-bar breakout, EMA 200, ADX 20, 2×ATR) were chosen on the same 2 years. The edge is modest: about 78 trades, profit factor about 1.46. **Paper trade 1–2 months before using real money.**
- **Lot rounding:** with ₹50,000 and a wide ATR stop you trade only 2–15 lots, so actual risk per trade is often below the target %.
- This is a backtest for education, not financial advice.
