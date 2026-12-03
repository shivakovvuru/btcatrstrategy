"""In-memory stand-in for DeltaClient that behaves like the exchange for the calls the bot makes.
Flags let tests simulate failures (no bracket on fill, bracket API rejected, network error)."""
import itertools

from algo.delta_client import DeltaAPIError, DeltaNetworkError

PRODUCT = dict(id=27, symbol="BTCUSD", tick_size="0.5", contract_value="0.001",
               settling_asset=dict(symbol="USD"))


class FakeDelta:
    env = "testnet"
    has_keys = True

    def __init__(self, price=60000.0, wallet_usd=1000.0):
        self.price = price
        self.wallet_usd = wallet_usd
        self.pos = 0
        self.entry = 0.0
        self.orders = {}               # id -> order dict (open stop orders)
        self.history = {}              # id -> order (filled market orders)
        self.fills = []
        self.calls = []
        self.ids = itertools.count(1000)
        self.drop_bracket_on_fill = False
        self.reject_position_bracket = False
        self.reject_stop_orders = False
        self.network_error_once = False
        self.now = 1_800_000_000

    # ------------------------------------------------------------ public
    def get_product(self, symbol):
        return PRODUCT

    def get_ticker(self, symbol):
        return dict(close=self.price, mark_price=str(self.price),
                    quotes=dict(best_ask=str(self.price + 0.5), best_bid=str(self.price - 0.5)))

    def get_candles(self, *a, **k):
        return []

    # ----------------------------------------------------------- private
    def get_wallet(self):
        return dict(result=[dict(asset_symbol="USD", balance=str(self.wallet_usd), available_balance=str(self.wallet_usd))])

    def get_position(self, pid):
        return dict(size=self.pos, entry_price=str(self.entry))

    def get_open_orders(self, pid):
        return [dict(o) for o in self.orders.values()]

    def get_order(self, oid):
        return self.history.get(oid) or self.orders.get(oid)

    def get_order_by_client_id(self, cid):
        return next((o for o in self.history.values() if o.get("client_order_id") == cid), None)

    def get_fills(self, pid, start_us=None):
        return [f for f in self.fills if start_us is None or f["created_at"] >= start_us]

    def set_leverage(self, pid, lev):
        self.calls.append(("leverage", lev))
        return dict(leverage=lev)

    def _fill(self, side, size, price, cid=None):
        signed = size if side == "buy" else -size
        if self.pos == 0 or (self.pos > 0) == (signed > 0):
            self.entry = price
        self.pos += signed
        if self.pos == 0:
            self.entry = 0.0
            self.orders.clear()          # Delta cancels the other bracket leg when the position closes
        self.fills.append(dict(side=side, size=size, price=str(price), created_at=self.now * 1_000_000))

    def place_order(self, body):
        self.calls.append(("place_order", dict(body)))
        if self.network_error_once:
            self.network_error_once = False
            oid = next(self.ids)
            self._market(body, oid)                       # it DID reach the exchange
            raise DeltaNetworkError("simulated timeout")
        if body.get("stop_order_type"):
            if self.reject_stop_orders:
                raise DeltaAPIError("rejected", status=400)
            oid = next(self.ids)
            self.orders[oid] = dict(id=oid, stop_order_type=body["stop_order_type"], stop_price=body["stop_price"],
                                    side=body["side"], size=body["size"], state="pending")
            return self.orders[oid]
        return self._market(body, next(self.ids))

    def _market(self, body, oid):
        px = self.price + (0.5 if body["side"] == "buy" else -0.5)
        if body.get("reduce_only"):
            size = min(abs(self.pos), body["size"])
        else:
            size = body["size"]
        self._fill(body["side"], size, px)
        o = dict(id=oid, state="closed", size=body["size"], unfilled_size=0, average_fill_price=str(px),
                 client_order_id=body.get("client_order_id"), side=body["side"])
        self.history[oid] = o
        if body.get("bracket_stop_loss_price") and not self.drop_bracket_on_fill:
            exit_side = "sell" if body["side"] == "buy" else "buy"
            for kind, key in (("stop_loss_order", "bracket_stop_loss_price"), ("take_profit_order", "bracket_take_profit_price")):
                i = next(self.ids)
                self.orders[i] = dict(id=i, stop_order_type=kind, stop_price=body[key], side=exit_side, size=size, state="pending")
        return o

    def edit_order(self, body):
        self.calls.append(("edit_order", dict(body)))
        self.orders[body["id"]]["stop_price"] = body["stop_price"]
        return self.orders[body["id"]]

    def place_position_bracket(self, body):
        self.calls.append(("position_bracket", dict(body)))
        if self.reject_position_bracket:
            raise DeltaAPIError("bracket rejected", status=400)
        exit_side = "sell" if self.pos > 0 else "buy"
        for kind, key in (("stop_loss_order", "stop_loss_order"), ("take_profit_order", "take_profit_order")):
            i = next(self.ids)
            self.orders[i] = dict(id=i, stop_order_type=kind, stop_price=body[key]["stop_price"], side=exit_side,
                                  size=abs(self.pos), state="pending")
        return dict(success=True)

    def cancel_all(self, pid):
        self.calls.append(("cancel_all", pid))
        self.orders.clear()
        return dict(success=True)

    # ---------------------------------------------------------- market sim
    def move(self, price):
        """Move the price and trigger stop orders like the exchange would."""
        self.price = price
        self.now += 60
        for o in list(self.orders.values()):
            sp = float(o["stop_price"])
            long_pos = self.pos > 0
            hit = (o["stop_order_type"] == "stop_loss_order" and ((long_pos and price <= sp) or (not long_pos and price >= sp))) or \
                  (o["stop_order_type"] == "take_profit_order" and ((long_pos and price >= sp) or (not long_pos and price <= sp)))
            if hit and self.pos != 0:
                self._fill(o["side"], abs(self.pos), sp)
                break
