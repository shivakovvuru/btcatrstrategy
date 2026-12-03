"""Trading engine: schedule, signal evaluation, entry with SL/TP, monitoring, daily limit, kill switch.

Timeline for every 4H candle (00/04/08/12/16/20 UTC = 05:30/09:30/13:30/17:30/21:30/01:30 IST):
  close + entry_delay_sec  -> fetch the last 1,500 closed 4H candles from Delta, compute the signal
  if LONG/SHORT and allowed -> size lots from INR risk, market entry with bracket SL/TP, verify protection
  every monitor_sec        -> check the open position (paper: 1m candles; live: exchange position)

The decision code (evaluate / monitor / close_trade) is data-driven so the same code path can be
replayed over historical candles (see replay()) and compared with the backtest.
"""
import threading
import time
import traceback

import numpy as np
import pandas as pd

from algo import risk
from algo.brokers import BrokerError, DeltaBroker, PaperBroker
from algo.delta_client import DeltaAPIError, DeltaClient
from algo.settings import STRATEGY, api_keys, live_allowed
from algo.strategy import TF_SEC, candles_to_df, last_closed_close_ts, latest_signal

MODES = ("paper", "testnet", "live")
N_CANDLES = 1500


class Engine:
    def __init__(self, settings, store, notifier=None, clock=time.time, offline=False):
        self.settings, self.store, self.notifier, self.clock = settings, store, notifier, clock
        self.lock = threading.RLock()
        self.mode = store.get("mode", "paper")
        self.enabled = store.get("enabled", False)
        self.last_eval_close = store.get(f"last_eval_close_{self.mode}", 0)
        self.last_signal = store.get(f"last_signal_{self.mode}")
        self.ticker, self.wallet, self.prot, self.external_pos = None, None, None, None
        self.last_monitor = self.last_ticker = 0.0
        self.paper_checked = store.get("paper_checked", 0)
        self.last_err = None
        self.thread, self.stop_evt = None, threading.Event()
        self.data = self.broker = self.product = None
        self.setup_error = None
        if not offline:
            self.try_setup()

    def try_setup(self):
        try:
            self.setup()
            self.setup_error = None
            return True
        except Exception as e:         # network down at start-up: keep the app running and retry
            self.setup_error = f"{e.__class__.__name__}: {e}"
            self.log("error", f"cannot connect to Delta ({self.mode}): {self.setup_error}")
            return False

    # ================================================================== helpers
    def cfg(self):
        return self.settings.all()

    def log(self, level, msg, notify=False):
        if level == "error" and msg == self.last_err:
            return
        self.last_err = msg if level == "error" else None
        self.store.event(level, msg)
        print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {level.upper():5} {msg}", flush=True)
        if notify and self.notifier:
            self.notifier.send(f"[{self.mode.upper()}] {msg}")

    def setup(self):
        """(Re)create the market-data client, product and broker for the current mode."""
        s = self.cfg()
        env = "testnet" if self.mode == "testnet" else "live"
        self.data = DeltaClient(env)
        self.product = self.data.get_product(s["symbol"])
        if self.mode == "paper":
            self.broker = PaperBroker(float(self.product["tick_size"]), float(self.product["contract_value"]))
        else:
            key, secret = api_keys(self.mode)
            self.broker = DeltaBroker(DeltaClient(env, key, secret), self.product, log=self.log)

    @property
    def tick(self):
        return self.broker.tick if self.broker else 0.0

    @property
    def cv(self):
        return self.broker.cv if self.broker else 0.001

    def capital(self, s, wallet=None):
        cap = s["capital_inr"] + (self.store.realised_pnl(self.mode) if s["compounding"] else 0.0)
        if wallet and s["cap_to_wallet"] and wallet.get("balance_inr") is not None:
            cap = min(cap, wallet["balance_inr"])
        return cap

    def trades_entered_today(self, now):
        day = risk.ist_day(now)
        return [t for t in self.store.closed_trades(self.mode) if t["entry_time"] and risk.ist_day(t["entry_time"]) == day]

    def day_start_equity(self, s, now):
        today = [t for t in self.store.trades(self.mode) if t["entry_time"] and risk.ist_day(t["entry_time"]) == risk.ist_day(now)
                 and t["equity_before"] is not None]
        return min(today, key=lambda t: t["id"])["equity_before"] if today else self.capital(s)

    # ================================================================ decisions
    def evaluate(self, df_closed, close_ts, price_fn, now):
        """Signal on the last closed candle and, if allowed, enter. price_fn(side) -> expected fill price."""
        s = self.cfg()
        sig = latest_signal(df_closed, STRATEGY)
        sig.update(close_ts=int(close_ts), evaluated_at=now, action="no signal")
        if sig["side"] != 0:
            blocker = self.entry_blocker(sig, s, now)
            if blocker:
                sig["action"] = f"skipped: {blocker}"
                self.log("info", f"{sig['signal']} signal at {pd.Timestamp(close_ts, unit='s', tz='Asia/Kolkata'):%d %b %H:%M} IST skipped: {blocker}")
            else:
                sig["action"] = self.enter(sig, s, price_fn(sig["side"]), now)
        self.last_signal = sig
        self.store.set(f"last_signal_{self.mode}", sig)
        return sig

    def entry_blocker(self, sig, s, now):
        if self.store.open_trade(self.mode):
            return "already in a trade"
        if self.store.has_signal(self.mode, sig["close_ts"]):
            return "this signal was already acted on"
        if now - sig["close_ts"] > s["max_entry_age_min"] * 60:
            return f"signal is older than {s['max_entry_age_min']} min"
        blocked, why = risk.daily_block(self.trades_entered_today(now), self.day_start_equity(s, now), s)
        if blocked:
            return "daily loss limit: " + why
        if self.broker.live_orders:
            pos = self.broker.position()
            if pos["size"] != 0:
                return f"exchange already has a {self.product['symbol']} position ({pos['size']} lots) not opened by the bot"
        return None

    def enter(self, sig, s, price_hint, now):
        side, sd, close_ts = sig["side"], sig["stop_dist"], sig["close_ts"]
        wallet = None
        if self.broker.live_orders:
            wallet = self.broker.wallet(s["fx"])
            self.wallet = wallet
        cap = self.capital(s, wallet)
        est_entry = price_hint * (1 + side * s["slippage_pct"] / 100)
        z = risk.size_trade(cap, est_entry, sd, s, self.cv)
        lots = z["lots"]
        if wallet and lots:
            per_lot_margin = est_entry * self.cv * s["fx"] / max(1, s["leverage"])
            fit = int(wallet["available_inr"] * 0.95 // per_lot_margin) if per_lot_margin else lots
            if fit < lots:
                self.log("warn", f"margin allows only {fit} of {lots} lots (available ₹{wallet['available_inr']:,.0f}); sizing down", notify=True)
                lots = fit
        if lots <= 0:
            self.log("warn", f"{sig['signal']} signal skipped: risk budget ₹{z['risk_inr']:,.0f} is smaller than one lot (₹{z['per_lot_inr']:,.0f})", notify=True)
            return "skipped: lot size is 0"
        est_sl, est_tp = risk.levels(est_entry, side, sd, STRATEGY["rr"], self.tick)
        cid = f"b4h{self.mode[0]}{int(close_ts)}{'L' if side == 1 else 'S'}"
        tid = self.store.insert_trade(mode=self.mode, symbol=s["symbol"], side=side, signal_time=int(close_ts),
                                      stop_dist=sd, lots=lots, risk_inr=z["risk_inr"], equity_before=cap,
                                      client_oid=cid, status="opening")
        try:
            res = self.broker.open(side, lots, price_hint, est_sl, est_tp, cid, s)
        except (BrokerError, DeltaAPIError) as e:
            self.store.update_trade(tid, status="error", note=str(e)[:500])
            self.log("error", f"ENTRY FAILED {sig['signal']} {lots} lots: {e}", notify=True)
            return f"entry failed: {e}"
        entry = res["fill"]
        sl, tp = risk.levels(entry, side, sd, STRATEGY["rr"], self.tick)
        self.store.update_trade(tid, status="open", entry_time=now, entry_price=entry, sl=sl, tp=tp,
                                lots=res["lots"], entry_order_id=res["order_id"])
        trade = self.store.trade(tid)
        prot = self.broker.protect(trade, s)
        self.prot = prot
        for a in prot["actions"]:
            self.log("info", a)
        self.log("trade", f"ENTERED {sig['signal']} {res['lots']} lots @ {entry:,.1f} | SL {sl:,.1f} | TP {tp:,.1f} | "
                          f"risk ₹{z['risk_inr']:,.0f} | stop {sd:,.0f} pts", notify=True)
        if not prot["sl_ok"]:
            self.log("error", "NO STOP-LOSS ON EXCHANGE after retries – closing the position for safety", notify=True)
            self.emergency_close(trade, "no stop-loss could be placed")
            return "entered but closed: stop-loss could not be placed"
        if not prot["tp_ok"]:
            self.log("warn", "take-profit order missing (stop-loss is in place)", notify=True)
        return f"entered {sig['signal']} {res['lots']} lots"

    def monitor(self, now, bars=None):
        """Check the open trade. bars (paper/replay): iterable of (time, high, low) since the last check."""
        s = self.cfg()
        trade = self.store.open_trade(self.mode)
        if not self.broker.live_orders:
            if not trade:
                return
            if bars is None:
                bars = self.paper_bars(trade, now)
            hit = PaperBroker.check_exit(trade, bars, s)
            if hit:
                self.close_trade(trade, *hit)
            return
        pos = self.broker.position()
        if not trade:
            self.external_pos = pos if pos["size"] != 0 else None
            return
        self.external_pos = None
        if pos["size"] == 0:
            info = self.broker.exit_info(trade)
            if not info:
                px = float((self.data.get_ticker(self.product["symbol"]) or {}).get("close") or trade["entry_price"])
                info = (px, "CLOSED", now)
                self.log("warn", "position is closed but no exit fill was found; using last price for P&L")
            self.close_trade(trade, *info)
            try:
                self.broker.c.cancel_all(self.broker.pid)       # remove any leftover bracket leg
            except DeltaAPIError as e:
                self.log("warn", f"could not cancel leftover orders: {e}")
            return
        prot = self.broker.protection(trade)
        self.prot = prot
        if not prot["sl_ok"]:
            self.log("error", "open position has NO stop-loss on the exchange – re-attaching", notify=True)
            prot = self.broker.protect(trade, s)
            self.prot = prot
            if not prot["sl_ok"]:
                self.emergency_close(trade, "stop-loss missing and could not be re-attached")

    def close_trade(self, trade, exit_px, reason, t):
        s = self.cfg()
        pnl = risk.pnl_inr(trade["side"], trade["entry_price"], exit_px, trade["lots"], s, self.cv)
        r_mult = pnl / trade["risk_inr"] if trade["risk_inr"] else 0
        self.store.update_trade(trade["id"], status="closed", exit_time=t, exit_price=exit_px, exit_reason=reason,
                                pnl_inr=pnl, r_mult=r_mult)
        self.prot = None
        side = "LONG" if trade["side"] == 1 else "SHORT"
        self.log("trade", f"{'STOP LOSS' if reason == 'SL' else 'TARGET 1:3' if reason == 'TP' else reason} – {side} closed @ {exit_px:,.1f} | "
                          f"P&L ₹{pnl:,.0f} ({r_mult:+.2f}R)", notify=True)

    def emergency_close(self, trade, why):
        if self.broker.live_orders:
            try:
                px = self.broker.close_all(f"kill{int(self.clock())}")
            except DeltaAPIError as e:
                self.log("error", f"EMERGENCY CLOSE FAILED: {e}. Close the position manually on Delta NOW.", notify=True)
                return
        else:
            px = self.broker.close_now(trade, self.last_price() or trade["entry_price"], self.cfg())
        self.close_trade(trade, px or self.last_price() or trade["entry_price"], "MANUAL" if why == "kill switch" else "EMERGENCY", self.clock())
        self.log("warn", f"position closed: {why}", notify=True)

    # =================================================================== live io
    def last_price(self):
        try:
            return float(self.data.get_ticker(self.product["symbol"])["close"])
        except (DeltaAPIError, KeyError, TypeError, ValueError):
            return None

    def paper_bars(self, trade, now):
        start = max(int(trade["entry_time"]), int(self.paper_checked or 0)) // 60 * 60
        rows = self.data.get_candles(self.product["symbol"], "1m", start, int(now) + 60)
        df = candles_to_df(rows)
        self.paper_checked = int(now) // 60 * 60          # re-check the current (forming) minute next time
        self.store.set("paper_checked", self.paper_checked)
        if df.empty:
            return []
        df = df[df.time >= start]
        return list(zip(df.time, df.high, df.low))

    def evaluate_live(self, close_ts, now):
        s = self.cfg()
        rows = self.data.get_candles(s["symbol"], "4h", close_ts - (N_CANDLES + 5) * TF_SEC, close_ts)
        df = candles_to_df(rows)
        df = df[df.time + TF_SEC <= now]
        if df.empty or int(df.time.iloc[-1]) != close_ts - TF_SEC:
            if now - close_ts > 300:
                self.log("error", f"4H candle closing at {close_ts} not available from Delta; skipping this candle")
                return True
            return False                                     # not published yet, try again shortly
        self.monitor(now)                                    # settle any exit before a new entry

        def price_fn(side):
            q = (self.data.get_ticker(s["symbol"]) or {})
            quotes = q.get("quotes") or {}
            p = quotes.get("best_ask") if side == 1 else quotes.get("best_bid")
            return float(p or q.get("close") or df.close.iloc[-1])
        sig = self.evaluate(df, close_ts, price_fn, now)
        self.log("info", f"4H close {pd.Timestamp(close_ts, unit='s', tz='Asia/Kolkata'):%d %b %H:%M} IST: close {sig['close']:,.1f}, "
                         f"EMA200 {sig['ema']:,.1f}, ADX {sig['adx']:.1f}, 40-bar H/L {sig['hh']:,.1f}/{sig['ll']:,.1f} → {sig['signal']} ({sig['action']})")
        return True

    def tick_once(self):
        now = self.clock()
        s = self.cfg()
        with self.lock:
            if self.broker is None:
                if now - self.last_ticker >= 30:
                    self.last_ticker = now
                    self.try_setup()
                return
            if now - self.last_ticker >= 10:
                self.last_ticker = now
                try:
                    self.ticker = self.data.get_ticker(s["symbol"])
                except DeltaAPIError as e:
                    self.log("error", f"ticker: {e}")
            if not self.enabled:
                return
            if now - self.last_monitor >= s["monitor_sec"]:
                self.last_monitor = now
                self.monitor(now)
                if self.broker.live_orders and now - (self.wallet or {}).get("_t", 0) > 120:
                    self.wallet = dict(self.broker.wallet(s["fx"]) or {}, _t=now)
            close_ts = last_closed_close_ts(now)
            if close_ts != self.last_eval_close and now >= close_ts + s["entry_delay_sec"]:
                if now - close_ts > s["max_entry_age_min"] * 60:
                    self.last_eval_close = close_ts           # started too late for this candle
                elif self.evaluate_live(close_ts, now):
                    self.last_eval_close = close_ts
                self.store.set(f"last_eval_close_{self.mode}", self.last_eval_close)

    def run_forever(self):
        while not self.stop_evt.wait(2):
            try:
                self.tick_once()
            except Exception as e:          # keep the loop alive; log and continue
                self.log("error", f"{e.__class__.__name__}: {e}")
                traceback.print_exc()

    def start_thread(self):
        if not self.thread or not self.thread.is_alive():
            self.thread = threading.Thread(target=self.run_forever, daemon=True, name="engine")
            self.thread.start()

    # ================================================================== controls
    def set_enabled(self, on):
        with self.lock:
            if on and self.mode != "paper" and not self.broker.c.has_keys:
                raise ValueError(f"{self.mode} API keys are missing in .env")
            self.enabled = bool(on)
            self.store.set("enabled", self.enabled)
            if on:
                # don't trade a candle that closed before the bot was switched on unless still fresh
                self.last_monitor = 0
            self.log("info", f"bot {'STARTED' if on else 'STOPPED'} in {self.mode.upper()} mode", notify=True)

    def set_mode(self, mode, confirm=""):
        with self.lock:
            if mode not in MODES:
                raise ValueError("unknown mode")
            if self.enabled:
                raise ValueError("stop the bot before changing mode")
            if self.store.open_trade(self.mode):
                raise ValueError(f"there is an open {self.mode} trade; close it first")
            if mode != "paper":
                key, secret = api_keys(mode)
                if not (key and secret):
                    raise ValueError(f"add the {mode} API key and secret to .env and restart the app")
            if mode == "live":
                if not live_allowed():
                    raise ValueError("live trading is disabled: set ALLOW_LIVE_TRADING=yes in .env and restart")
                if confirm != "LIVE":
                    raise ValueError("type LIVE to confirm real-money trading")
            old = (self.mode, self.data, self.product, self.broker)
            self.mode = mode
            try:
                self.setup()
            except Exception as e:
                self.mode, self.data, self.product, self.broker = old
                raise ValueError(f"cannot connect to Delta {mode.upper()} ({e.__class__.__name__}: {e}); staying in {old[0].upper()}")
            self.store.set("mode", mode)
            self.last_eval_close = self.store.get(f"last_eval_close_{mode}", 0)
            self.last_signal = self.store.get(f"last_signal_{mode}")
            self.wallet = self.prot = self.external_pos = None
            self.setup_error = None
            self.log("info", f"mode changed to {mode.upper()}", notify=True)

    def evaluate_now(self):
        """Re-check the most recent closed candle (entry still subject to max_entry_age_min)."""
        with self.lock:
            now = self.clock()
            close_ts = last_closed_close_ts(now)
            if self.evaluate_live(close_ts, now):
                self.last_eval_close = close_ts
                self.store.set(f"last_eval_close_{self.mode}", close_ts)
            return self.last_signal

    def kill(self):
        with self.lock:
            self.enabled = False
            self.store.set("enabled", False)
            trade = self.store.open_trade(self.mode)
            if trade:
                self.emergency_close(trade, "kill switch")
            elif self.broker.live_orders:
                self.broker.close_all(f"kill{int(self.clock())}")
            self.log("warn", "KILL SWITCH: bot stopped, orders cancelled, position closed", notify=True)

    def test_bracket(self, confirm=""):
        """Exchange self-test: 1 lot long with SL -1% / TP +1%, verify both orders exist, then close."""
        with self.lock:
            if not self.broker.live_orders:
                raise ValueError("switch to TESTNET (or LIVE) to test real order placement")
            if self.enabled:
                raise ValueError("stop the bot first")
            if self.mode == "live" and confirm != "TEST LIVE":
                raise ValueError("type TEST LIVE to place a real 1-lot test order")
            if self.store.open_trade(self.mode) or self.broker.position()["size"] != 0:
                raise ValueError("there is already a position; the test needs a flat account")
            s = self.cfg()
            steps = []
            px = float(self.data.get_ticker(s["symbol"])["quotes"]["best_ask"])
            res = self.broker.open(1, 1, px, px * 0.99, px * 1.01, f"test{int(self.clock())}", s)
            steps.append(f"entry filled: 1 lot @ {res['fill']:,.1f}")
            fake = dict(side=1, lots=1, sl=risk.round_tick(res["fill"] * 0.99, self.tick), tp=risk.round_tick(res["fill"] * 1.01, self.tick))
            prot = self.broker.protect(fake, s)
            steps += prot["actions"]
            p2 = self.broker.protection(fake)
            steps.append(f"stop-loss on exchange: {'YES @ ' + format(p2['sl'], ',.1f') if p2['sl_ok'] else 'NO'}")
            steps.append(f"take-profit on exchange: {'YES @ ' + format(p2['tp'], ',.1f') if p2['tp_ok'] else 'NO'}")
            exit_px = self.broker.close_all(f"tclose{int(self.clock())}")
            steps.append(f"position closed @ {exit_px:,.1f}" if exit_px else "position closed")
            ok = p2["sl_ok"] and p2["tp_ok"] and self.broker.position()["size"] == 0
            for st in steps:
                self.log("info", "bracket test: " + st)
            self.log("info" if ok else "error", f"bracket test {'PASSED' if ok else 'FAILED'}", notify=True)
            return dict(ok=ok, steps=steps)

    # ==================================================================== status
    def status(self):
        s = self.cfg()
        now = self.clock()
        if self.broker is None:
            return dict(now=now, mode=self.mode, enabled=self.enabled, setup_error=self.setup_error, settings=s,
                        strategy=STRATEGY, stats={}, daily={}, ticker={}, signal=self.last_signal)
        trade = self.store.open_trade(self.mode)
        t = self.ticker or {}
        mark = float(t.get("mark_price") or t.get("close") or 0) or None
        cap = self.capital(s, self.wallet if self.broker and self.broker.live_orders else None)
        upnl = None
        if trade and mark:
            upnl = risk.pnl_inr(trade["side"], trade["entry_price"], mark, trade["lots"], s, self.cv)
        preview = None
        if self.last_signal and mark:
            preview = risk.size_trade(cap, mark, self.last_signal["stop_dist"], s, self.cv)
            preview["stop_dist"] = self.last_signal["stop_dist"]
            preview["long"] = risk.levels(mark, 1, self.last_signal["stop_dist"], STRATEGY["rr"], self.tick)
            preview["short"] = risk.levels(mark, -1, self.last_signal["stop_dist"], STRATEGY["rr"], self.tick)
        closed = self.store.closed_trades(self.mode)
        wins = sum(1 for x in closed if x["pnl_inr"] > 0)
        blocked, why = risk.daily_block(self.trades_entered_today(now), self.day_start_equity(s, now), s)
        nxt = last_closed_close_ts(now) + TF_SEC
        return dict(
            now=now, mode=self.mode, enabled=self.enabled, next_close=nxt, next_eval=nxt + s["entry_delay_sec"],
            product=dict(symbol=self.product["symbol"], id=self.product["id"], tick=self.tick, contract_value=self.cv) if self.product else None,
            ticker=dict(mark=mark, last=t.get("close"), bid=(t.get("quotes") or {}).get("best_bid"), ask=(t.get("quotes") or {}).get("best_ask")),
            signal=self.last_signal, trade=trade, upnl=upnl, protection=self.prot, external_position=self.external_pos,
            wallet={k: v for k, v in (self.wallet or {}).items() if k != "_t"} or None,
            capital=cap, realised=self.store.realised_pnl(self.mode), preview=preview,
            stats=dict(trades=len(closed), wins=wins, losses=len(closed) - wins,
                       win_rate=wins / len(closed) * 100 if closed else 0, net=sum(x["pnl_inr"] for x in closed)),
            daily=dict(blocked=blocked, reason=why, today_pnl=sum(x["pnl_inr"] for x in self.trades_entered_today(now))),
            strategy=STRATEGY, settings=s, setup_error=None,
        )


# ============================================================================ replay
class _DictSettings:
    def __init__(self, d):
        self.d = d

    def all(self):
        return dict(self.d)

    def get(self, k):
        return self.d[k]


def replay(df4, exit_bars, settings_dict, start_ts, end_ts, store):
    """Run the engine's own decision code over historical candles (paper broker).
    df4: 4H candles with time (start, s) / open/high/low/close. exit_bars: finer candles for SL/TP checks."""
    eng = Engine(_DictSettings(settings_dict), store, clock=lambda: 0, offline=True)
    eng.mode, eng.enabled = "paper", True
    eng.broker = PaperBroker(tick=0.0, contract_value=0.001)
    eng.product = dict(symbol=settings_dict["symbol"], id=0)
    t4, o4 = df4.time.to_numpy(), df4.open.to_numpy()
    tb, hb, lb = exit_bars.time.to_numpy(), exit_bars.high.to_numpy(), exit_bars.low.to_numpy()
    for i in range(len(df4) - 1):
        t_open, t_close = int(t4[i]), int(t4[i]) + TF_SEC
        if t_close > end_ts:
            break
        tr = store.open_trade("paper")
        if tr:
            a, b = np.searchsorted(tb, max(t_open, tr["entry_time"])), np.searchsorted(tb, t_close)
            eng.monitor(t_close, bars=zip(tb[a:b], hb[a:b], lb[a:b]))
        if t_close < start_ts or i < N_CANDLES // 3:
            continue
        nxt = float(o4[i + 1])
        eng.evaluate(df4.iloc[max(0, i + 1 - N_CANDLES):i + 1], t_close, lambda side: nxt, t_close)
    return eng
