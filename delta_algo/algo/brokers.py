"""Order execution.

PaperBroker  – no orders; fills at the given price (+ slippage) and detects SL/TP hits from candles.
DeltaBroker  – real orders on Delta Exchange India (testnet or live):
  1. set leverage
  2. MARKET entry with a bracket SL + TP attached (levels estimated from the current price),
     so the position is protected from the moment it exists
  3. read the actual fill price, move SL/TP to the exact strategy levels
  4. verify an SL and a TP order exist; if not, attach a position bracket; if that also fails,
     the engine closes the position (never leave a position without a stop)
"""
import time
from datetime import datetime

from algo.delta_client import DeltaAPIError, DeltaNetworkError


def _ts(v):
    """Delta timestamps: microseconds (int/str) or ISO 8601 -> seconds."""
    if v is None:
        return None
    try:
        x = float(v)
        return x / 1e6 if x > 1e12 else x
    except (TypeError, ValueError):
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()


class BrokerError(Exception):
    pass


# =========================================================================== paper
class PaperBroker:
    name = "paper"
    live_orders = False

    def __init__(self, tick=0.5, contract_value=0.001):
        self.tick, self.cv = tick, contract_value

    def wallet(self, fx):
        return None

    def open(self, side, lots, price_hint, est_sl, est_tp, cid, s):
        fill = price_hint * (1 + side * s["slippage_pct"] / 100)
        return dict(order_id=f"paper-{cid}", fill=fill, lots=lots)

    def protect(self, trade, s):
        return dict(sl_ok=True, tp_ok=True, actions=[])

    def protection(self, trade):
        return dict(sl=trade["sl"], tp=trade["tp"], sl_ok=True, tp_ok=True)

    def position(self, trade=None):
        return dict(size=(trade["side"] * trade["lots"]) if trade else 0, entry_price=trade["entry_price"] if trade else 0)

    @staticmethod
    def check_exit(trade, bars, s):
        """bars: iterable of (time_s, high, low) at or after entry, oldest first. Stop wins if a bar touches both."""
        side, sl, tp = trade["side"], trade["sl"], trade["tp"]
        slip = s["slippage_pct"] / 100
        for t, h, l in bars:
            if (l <= sl) if side == 1 else (h >= sl):
                return float(sl * (1 - side * slip)), "SL", int(t)
            if (h >= tp) if side == 1 else (l <= tp):
                return float(tp), "TP", int(t)
        return None

    def close_now(self, trade, price, s):
        return price * (1 - trade["side"] * s["slippage_pct"] / 100)


# =========================================================================== delta
class DeltaBroker:
    live_orders = True

    def __init__(self, client, product, log=print):
        self.c = client
        self.name = client.env
        self.pid = int(product["id"])
        self.symbol = product["symbol"]
        self.tick = float(product["tick_size"])
        self.cv = float(product["contract_value"])
        self.settle = (product.get("settling_asset") or {}).get("symbol", "USD")
        self.log = log

    def px(self, p):
        return f"{round(round(p / self.tick) * self.tick, 8):.8f}".rstrip("0").rstrip(".")

    # ---------------------------------------------------------------- account
    def wallet(self, fx):
        data = self.c.get_wallet()
        rows = data.get("result") or []
        row = next((r for r in rows if r.get("asset_symbol") == self.settle), None) or \
            next((r for r in rows if r.get("asset_symbol") in ("USD", "INR")), None)
        if not row:
            return None
        bal, avail = float(row.get("balance") or 0), float(row.get("available_balance") or 0)
        k = 1.0 if row["asset_symbol"] == "INR" else fx
        return dict(asset=row["asset_symbol"], balance=bal, available=avail, balance_inr=bal * k, available_inr=avail * k)

    def position(self, trade=None):
        r = self.c.get_position(self.pid) or {}
        return dict(size=int(float(r.get("size") or 0)), entry_price=float(r.get("entry_price") or 0))

    # ------------------------------------------------------------------ entry
    def _wait_filled(self, order, timeout=15):
        t0 = time.time()
        while True:
            unfilled = int(order.get("unfilled_size") or 0)
            if order.get("state") in ("closed", "cancelled") or (unfilled == 0 and order.get("average_fill_price")):
                return order
            if time.time() - t0 > timeout:
                return order
            time.sleep(0.7)
            order = self.c.get_order(order["id"])

    def open(self, side, lots, price_hint, est_sl, est_tp, cid, s):
        self.c.set_leverage(self.pid, s["leverage"])
        body = dict(product_id=self.pid, product_symbol=self.symbol, size=int(lots),
                    side="buy" if side == 1 else "sell", order_type="market_order",
                    bracket_stop_loss_price=self.px(est_sl), bracket_take_profit_price=self.px(est_tp),
                    bracket_stop_trigger_method=s["stop_trigger"], client_order_id=cid)
        try:
            order = self.c.place_order(body)
        except DeltaNetworkError:
            # The order may have reached the exchange. Look it up instead of re-sending it.
            self.log("warn", f"network error while placing {cid}; checking whether it was accepted")
            time.sleep(2)
            try:
                order = self.c.get_order_by_client_id(cid)
            except DeltaAPIError:
                order = None
            if not order:
                pos = self.position()
                if pos["size"] == 0:
                    raise BrokerError("entry order was not accepted (network error)")
                return dict(order_id=None, fill=pos["entry_price"], lots=abs(pos["size"]))
        order = self._wait_filled(order)
        filled = int(order.get("size") or lots) - int(order.get("unfilled_size") or 0)
        fill = float(order.get("average_fill_price") or 0)
        if filled <= 0 or fill <= 0:
            pos = self.position()
            if pos["size"] == 0:
                raise BrokerError(f"entry not filled (state={order.get('state')})")
            filled, fill = abs(pos["size"]), pos["entry_price"]
        return dict(order_id=str(order.get("id")), fill=fill, lots=filled)

    # ------------------------------------------------------------- protection
    def _brackets(self):
        orders = self.c.get_open_orders(self.pid) or []
        sl = [o for o in orders if o.get("stop_order_type") == "stop_loss_order"]
        tp = [o for o in orders if o.get("stop_order_type") == "take_profit_order"]
        return sl, tp

    def protection(self, trade):
        sl, tp = self._brackets()
        return dict(sl=float(sl[0]["stop_price"]) if sl else None, tp=float(tp[0]["stop_price"]) if tp else None,
                    sl_ok=bool(sl), tp_ok=bool(tp))

    def protect(self, trade, s, attempts=4):
        """Ensure exactly-placed SL and TP orders exist for the open position."""
        actions = []
        side, sl_px, tp_px = trade["side"], trade["sl"], trade["tp"]
        exit_side = "sell" if side == 1 else "buy"
        for i in range(attempts):
            sl, tp = self._brackets()
            if sl and tp:
                for o, want, name in ((sl[0], sl_px, "SL"), (tp[0], tp_px, "TP")):
                    if abs(float(o.get("stop_price") or 0) - want) >= self.tick:
                        try:
                            self.c.edit_order(dict(id=o["id"], product_id=self.pid, stop_price=self.px(want)))
                            actions.append(f"moved {name} to {self.px(want)}")
                        except DeltaAPIError as e:
                            actions.append(f"could not move {name}: {e}")
                return dict(sl_ok=True, tp_ok=True, actions=actions)
            if i == 0:
                time.sleep(1.5)          # brackets can take a moment to appear after the fill
                continue
            try:
                if not sl and not tp:
                    self.c.place_position_bracket(dict(
                        product_id=self.pid, product_symbol=self.symbol,
                        stop_loss_order=dict(order_type="market_order", stop_price=self.px(sl_px)),
                        take_profit_order=dict(order_type="market_order", stop_price=self.px(tp_px)),
                        bracket_stop_trigger_method=s["stop_trigger"]))
                    actions.append("attached position bracket")
                else:
                    kind, px = ("stop_loss_order", sl_px) if not sl else ("take_profit_order", tp_px)
                    self.c.place_order(dict(product_id=self.pid, product_symbol=self.symbol, size=int(trade["lots"]),
                                            side=exit_side, order_type="market_order", stop_order_type=kind,
                                            stop_price=self.px(px), stop_trigger_method=s["stop_trigger"], reduce_only=True))
                    actions.append(f"placed missing {kind}")
            except DeltaAPIError as e:
                actions.append(f"protection attempt failed: {e}")
            time.sleep(1.5)
        sl, tp = self._brackets()
        return dict(sl_ok=bool(sl), tp_ok=bool(tp), actions=actions)

    # ------------------------------------------------------------------- exit
    def close_all(self, cid):
        """Cancel every BTCUSD order, then flatten the position at market."""
        self.c.cancel_all(self.pid)
        pos = self.position()
        if pos["size"] == 0:
            return None
        order = self.c.place_order(dict(product_id=self.pid, product_symbol=self.symbol, size=abs(pos["size"]),
                                        side="sell" if pos["size"] > 0 else "buy", order_type="market_order",
                                        reduce_only=True, client_order_id=cid))
        order = self._wait_filled(order)
        return float(order.get("average_fill_price") or 0) or None

    def exit_info(self, trade):
        """Exit price/time of a closed position from the fills after entry."""
        start_us = int((trade["entry_time"] or 0) * 1e6)
        fills = self.c.get_fills(self.pid, start_us) or []
        exit_side = "sell" if trade["side"] == 1 else "buy"
        xs = [f for f in fills if f.get("side") == exit_side and (_ts(f.get("created_at")) or 0) >= (trade["entry_time"] or 0)]
        if not xs:
            return None
        size = sum(abs(float(f.get("size") or 0)) for f in xs)
        price = sum(float(f["price"]) * abs(float(f.get("size") or 0)) for f in xs) / size if size else float(xs[0]["price"])
        t = max(_ts(f.get("created_at")) or 0 for f in xs)
        reason = "SL" if abs(price - trade["sl"]) <= abs(price - trade["tp"]) else "TP"
        return price, reason, t
