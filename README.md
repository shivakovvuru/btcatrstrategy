# BTC 4H ATR Breakout Strategy

A Bitcoin trend-following strategy with a fixed 1:3 risk-to-reward, from research and backtest through to automated trading on Delta Exchange India.

| Folder | What it is | Start here |
|---|---|---|
| [`btc_strategy/`](btc_strategy/README.md) | Research and backtest (2 years, INR lot sizing), offline lot-size calculator page, TradingView indicator | Open `btc_strategy/btc_strategy.html` in a browser · `btc_strategy/tradingview/btc_4h_breakout.pine` |
| [`delta_algo/`](delta_algo/README.md) | Algo trading bot and web dashboard for Delta Exchange India (paper / testnet / live) | `cd delta_algo && python run_app.py`, then open http://127.0.0.1:8800 |

## Strategy (both folders)
- **Timeframe:** 4H BTCUSD.
- **Long entry:** close above the previous 40-candle high, above EMA 200, with ADX(14) ≥ 20.
- **Short entry:** close below the previous 40-candle low, below EMA 200, with ADX(14) ≥ 20.
- **Stop loss:** 2 × ATR(14).
- **Take profit:** 3 × stop distance (1:3).
- **Risk:** % of capital per trade, with a daily loss limit. 1 lot = 0.001 BTC.

Backtest (Dec 2024 – Nov 2026, ₹50,000, 2% risk): 78 trades, 34.6% win rate, +50.4%, max drawdown −12.5%. Buy and hold lost 37.3% over the same period. See `btc_strategy/README.md` for the details and caveats.

## Quick start
```powershell
pip install -r btc_strategy/requirements.txt -r delta_algo/requirements.txt
cd btc_strategy; python run.py          # backtest + rebuild page + tests
cd ../delta_algo; python run_app.py     # trading dashboard (paper mode by default)
```

API keys are entered in the dashboard and stored only in `delta_algo/.env`, which git ignores. Never commit that file.

This is not financial advice. Leveraged trading can lose more than the planned risk.
