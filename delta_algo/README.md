# Delta Exchange India Algo: BTC 4H Trend Breakout (1:3)

This bot trades the backtested strategy automatically on Delta Exchange India. It runs a local web dashboard where you add API keys, test the connection, choose the mode and watch trades.

| | |
|---|---|
| Instrument | BTCUSD perpetual on Delta India (1 lot = 0.001 BTC) |
| Entry | At every 4H close (05:30, 09:30, 13:30, 17:30, 21:30, 01:30 IST): close beyond the previous 40-candle high/low, on the EMA 200 side, ADX(14) ≥ 20 |
| Stop loss | 2 × ATR(14), placed on Delta with the entry order |
| Take profit | 3 × stop distance (1:3), placed on Delta with the entry order |
| Risk | Capital × daily risk % ÷ max losing trades per day (default ₹50,000 × 2% = ₹1,000). No new entries after the daily loss limit |
| Positions | One at a time, BTCUSD only |

**Do not trade BTCUSD by hand in the same Delta account while the bot runs.** The bot treats every BTCUSD order as its own and blocks new entries if it finds a position it didn't open.

---

## 1. How an order is placed

1. **Signal check:** 20 seconds after the 4H close, the bot fetches the last 1,500 closed 4H candles from Delta and computes the signal.
2. **Lot sizing:** if there's a signal and nothing blocks it, the bot computes lots from your ₹ risk, including fees. It caps lots by the max-notional setting and by available margin.
3. **Leverage:** it sets the leverage on Delta (default 10x).
4. **Entry:** it sends a **market order with the bracket SL and TP attached**. The position is protected from the moment it exists.
5. **Exact levels:** it reads the actual fill price and moves SL/TP to exactly entry ∓ 2×ATR and entry ± 6×ATR.
6. **Protection check:** it confirms both orders exist on Delta. If they don't, it attaches a position bracket. **If no stop loss can be placed, it closes the position immediately.**
7. **Monitoring:** every 20 seconds it checks the position. When Delta closes it at SL or TP, the bot records the exit price and P&L and cancels any leftover order. If a stop loss ever goes missing, it re-attaches one.

SL and TP live **on Delta's servers**. If your PC, internet or the bot stops, open trades stay protected.

**Other safety rules:**
- **Real money is opt-in:** live trading needs two confirmations ("ALLOW LIVE", then "LIVE").
- **No duplicate orders:** each signal is traded once (stored in the database). On a network error, the bot looks up the order instead of re-sending it.
- **Late signals are skipped:** if more than 30 minutes have passed since the candle closed, the bot doesn't enter.
- **Kill switch:** stops the bot, cancels all BTCUSD orders and closes the position at market.

---

## 2. Setup (step by step)

### Step 1: Install and start
```powershell
cd C:\Users\shiva.kovvuru\Documents\Kiro\delta_algo
pip install -r requirements.txt
python run_app.py
```
The first run creates `.env` with a random **dashboard password** and prints it. Open **http://127.0.0.1:8800** and log in.

### Step 2: Run in PAPER mode first (no keys needed)
1. Check the **Risk & execution settings** (capital ₹, daily risk %, leverage and so on), then click **Save settings**.
2. Click **Start bot**. Paper mode uses live Delta prices, simulates fills, and records trades without sending orders.

### Step 3: Create TESTNET (demo) API keys
1. Log in at **https://demo.delta.exchange** (the Delta India demo account), open **API Management**, and create a key with **Read Data + Trading**.
2. Whitelist your PC's public IP. The dashboard shows it after a connection test.
3. In the dashboard, open **Delta API keys & connection** and choose **TESTNET**. Paste the key and secret, then click **Test connection**.

The test is read-only. It checks, in order:

| Check | What it proves |
|---|---|
| Delta API reachable | Internet and Delta are up. HTTP 503 means Delta is under maintenance |
| PC clock | Delta rejects signatures older than 5 seconds |
| Key, secret, IP & Trading permission | Authentication works. Each failure says exactly what to fix: wrong key, wrong environment, wrong secret, IP not whitelisted, missing permission |
| Read position / open orders / leverage | The bot can see everything it needs |

4. When all checks show ✓, click **Save keys**. They are written to `.env` on this PC only, and the secret is never shown again.

### Step 4: TESTNET bracket self-test
1. Under **Trading mode**, choose **TESTNET** and click **Switch mode**.
2. Click **Run bracket test**. It buys 1 lot, checks that the SL (−1%) and TP (+1%) orders exist on Delta, then closes the position. The result should be **PASSED**.
3. Start the bot on testnet and let it trade a few signals. Compare its trades with the TradingView indicator.

### Step 5: LIVE (real money)
1. Create a key on the real account (https://www.delta.exchange/app/account/manageapikeys) with Trading permission and your whitelisted IP.
2. In the dashboard, choose **LIVE**, then **Test connection** and **Save keys**.
3. Click **Allow live trading** and type `ALLOW LIVE`. Then switch mode to **LIVE** and type `LIVE`.
4. Optional: run the bracket test on live (1 real lot, about ₹5,000 notional, closed immediately; type `TEST LIVE`).
5. Start with **1% daily risk** for the first weeks, then click **Start bot**. The header turns red in LIVE mode.

---

## 3. Running it reliably

- **Always on:** the bot checks the market only while `run_app.py` is running. Keep the PC on and stop Windows from sleeping (Settings → Power → Sleep: Never), or run it on an always-on machine in India with a **static IP**. Delta only accepts Indian IPs on the whitelist.
- **Changing IP:** if your home IP changes, Delta rejects requests and the dashboard shows *IP not whitelisted* with the new IP. Update the whitelist on Delta.
- **Telegram alerts (optional):** add `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` to `.env` and restart. You get a message for every entry, SL/TP exit, error and kill switch.
- **Stopping safely:** stopping the bot or closing the app leaves any open position with its SL/TP on Delta. Use the **Kill switch** to exit everything.

---

## 4. What was tested

Run all tests with `python -m unittest discover -s tests -t .` (about 2.5 minutes).

| Test | Result |
|---|---|
| `test_replay` | The bot's own decision code, replayed over 2 years of candles, reproduces the backtest **trade for trade**: 78 trades, 27 wins, ₹25,199.68 |
| `test_units` | Signals identical to the backtest on every 4H candle. Lot sizing matches the HTML page (5 lots for 1,961 pts, 30 lots for 300 pts). Signature format, 1:3 levels, daily limit, settings limits |
| `test_live_flow` | Order flow against a simulated exchange: exact SL/TP at 1:3, leverage set, long and short, missing bracket re-attached, **position closed if no stop can be placed**, no double order after a network error, SL/TP exits recorded, daily limit, external position blocks entries, kill switch, margin cap, bracket self-test |
| `test_web` | Login, CSRF header, the secret never sent to the browser, key save/remove, live-mode guards, settings validation. A real read-only key check against Delta (wrong keys give a clear "Key not found"). Live Delta signal evaluation |

**Not yet tested with real keys:** placing real orders on Delta. The order formats follow Delta's API docs, but the bracket self-test on testnet (Step 4) is the first real check. Delta testnet returned HTTP 503 (maintenance) during development, so run Step 4 before going live.

The bot computes signals on **Delta's own BTCUSD candles**. The backtest used Binance BTCUSDT. The two prices track closely, but an occasional signal can differ.

---

## 5. Files

```
delta_algo/
├── run_app.py            ← start the dashboard
├── .env                  ← your secrets (created on first run; never share or commit)
├── .env.example
├── algo/
│   ├── strategy.py       ← signal rules (same as the backtest)
│   ├── risk.py           ← lots, SL/TP, P&L, daily loss limit
│   ├── delta_client.py   ← Delta India REST client (HMAC signing, clock sync, retries)
│   ├── brokers.py        ← PaperBroker and DeltaBroker (entry + bracket + protection)
│   ├── engine.py         ← 4H schedule, entries, monitoring, kill switch, replay
│   ├── keycheck.py       ← read-only API key validation
│   ├── settings.py       ← settings and .env handling
│   ├── store.py          ← SQLite: trades, events, state (data/bot.db)
│   └── notify.py         ← Telegram alerts
├── web/
│   ├── app.py            ← dashboard API (login, keys, mode, settings, kill switch)
│   └── static/           ← index.html (dashboard), login.html
├── tests/                ← see section 4
└── data/                 ← bot.db, settings.json (created at runtime)
```

This is software for your own account. Trading with leverage can lose more than the planned risk if the price gaps past the stop. It is not financial advice.
