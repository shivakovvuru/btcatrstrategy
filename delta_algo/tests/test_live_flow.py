"""Live order path (DeltaBroker + Engine) against a simulated exchange."""
import unittest

from algo import risk
from algo.brokers import DeltaBroker
from algo.engine import Engine, _DictSettings
from algo.settings import STRATEGY
from algo.store import Store
from tests.fake_delta import PRODUCT, FakeDelta
from tests.helpers import DEFAULTS

STOP = 1960.0   # ~ 2 x ATR


def make(price=60000.0, wallet_usd=1000.0, **settings):
    fake = FakeDelta(price, wallet_usd)
    s = dict(DEFAULTS, **settings)
    eng = Engine(_DictSettings(s), Store(":memory:"), clock=lambda: fake.now, offline=True)
    eng.mode, eng.enabled = "testnet", True
    eng.product, eng.data = PRODUCT, fake
    eng.broker = DeltaBroker(fake, PRODUCT, log=eng.log)
    return eng, fake


def signal(side, close_ts):
    return dict(side=side, signal="LONG" if side == 1 else "SHORT", stop_dist=STOP, close_ts=close_ts,
                close=60000.0, ema=58000.0, atr=STOP / 2, adx=25.0, hh=59900.0, ll=55000.0, checks={})


def enter(eng, fake, side=1):
    sig = signal(side, fake.now)
    return eng.enter(sig, eng.cfg(), fake.price + (0.5 if side == 1 else -0.5), fake.now)


class LiveFlow(unittest.TestCase):
    def test_entry_has_exact_sl_tp_and_leverage(self):
        eng, fake = make()
        msg = enter(eng, fake, 1)
        self.assertIn("entered LONG", msg)
        t = eng.store.open_trade("testnet")
        z = risk.size_trade(50000.0, 60000.5 * 1.0002, STOP, eng.cfg())
        self.assertEqual(t["lots"], z["lots"])
        self.assertEqual(fake.pos, z["lots"])
        self.assertIn(("leverage", 10), fake.calls)
        order = next(c[1] for c in fake.calls if c[0] == "place_order")
        self.assertEqual(order["order_type"], "market_order")
        self.assertIn("bracket_stop_loss_price", order)
        self.assertIn("bracket_take_profit_price", order)
        p = eng.broker.protection(t)
        self.assertEqual(p["sl"], risk.round_tick(t["entry_price"] - STOP, 0.5))
        self.assertEqual(p["tp"], risk.round_tick(t["entry_price"] + 3 * STOP, 0.5))
        self.assertAlmostEqual((p["tp"] - t["entry_price"]) / (t["entry_price"] - p["sl"]), 3.0, delta=0.001)

    def test_short_levels(self):
        eng, fake = make()
        enter(eng, fake, -1)
        t = eng.store.open_trade("testnet")
        self.assertLess(fake.pos, 0)
        p = eng.broker.protection(t)
        self.assertGreater(p["sl"], t["entry_price"])
        self.assertLess(p["tp"], t["entry_price"])

    def test_missing_bracket_is_attached(self):
        eng, fake = make()
        fake.drop_bracket_on_fill = True
        enter(eng, fake, 1)
        self.assertTrue(any(c[0] == "position_bracket" for c in fake.calls))
        self.assertTrue(eng.broker.protection(eng.store.open_trade("testnet"))["sl_ok"])

    def test_no_stop_possible_closes_position(self):
        eng, fake = make()
        fake.drop_bracket_on_fill = True
        fake.reject_position_bracket = True
        fake.reject_stop_orders = True
        msg = enter(eng, fake, 1)
        self.assertIn("closed", msg)
        self.assertEqual(fake.pos, 0)
        self.assertIsNone(eng.store.open_trade("testnet"))
        self.assertEqual(eng.store.trades("testnet")[0]["exit_reason"], "EMERGENCY")

    def test_network_error_does_not_double_order(self):
        eng, fake = make()
        fake.network_error_once = True
        enter(eng, fake, 1)
        entries = [c for c in fake.calls if c[0] == "place_order" and not c[1].get("stop_order_type")]
        self.assertEqual(len(entries), 1)
        self.assertEqual(eng.store.open_trade("testnet")["lots"], fake.pos)

    def test_stop_loss_exit_is_recorded(self):
        eng, fake = make()
        enter(eng, fake, 1)
        t = eng.store.open_trade("testnet")
        fake.move(t["sl"] - 10)
        eng.monitor(fake.now)
        closed = eng.store.trades("testnet")[0]
        self.assertEqual(closed["status"], "closed")
        self.assertEqual(closed["exit_reason"], "SL")
        self.assertAlmostEqual(closed["r_mult"], -1.0, delta=0.15)
        self.assertEqual(fake.orders, {})

    def test_take_profit_exit_is_3R(self):
        eng, fake = make()
        enter(eng, fake, 1)
        t = eng.store.open_trade("testnet")
        fake.move(t["tp"] + 10)
        eng.monitor(fake.now)
        closed = eng.store.trades("testnet")[0]
        self.assertEqual(closed["exit_reason"], "TP")
        price_r = (closed["exit_price"] - closed["entry_price"]) / (closed["entry_price"] - closed["sl"])
        self.assertAlmostEqual(price_r, 3.0, delta=0.01)          # exit exactly at 3 x stop distance
        self.assertGreater(closed["r_mult"], 2.3)                 # vs ₹ risk budget, after fees and lot rounding

    def test_daily_limit_blocks_after_loss(self):
        eng, fake = make()
        enter(eng, fake, 1)
        fake.move(eng.store.open_trade("testnet")["sl"] - 10)
        eng.monitor(fake.now)
        fake.now += 4 * 3600 if fake.now % 86400 < 40000 else 60
        why = eng.entry_blocker(signal(1, fake.now), eng.cfg(), fake.now)
        same_day = risk.ist_day(fake.now) == risk.ist_day(eng.store.trades("testnet")[0]["entry_time"])
        if same_day:
            self.assertIn("daily loss limit", why or "")

    def test_external_position_blocks_entry(self):
        eng, fake = make()
        fake.pos, fake.entry = 5, 60000.0
        self.assertIn("not opened by the bot", eng.entry_blocker(signal(1, fake.now), eng.cfg(), fake.now))

    def test_same_signal_not_traded_twice(self):
        eng, fake = make()
        sig = signal(1, fake.now)
        eng.enter(sig, eng.cfg(), fake.price, fake.now)
        fake.move(eng.store.open_trade("testnet")["tp"] + 1)
        eng.monitor(fake.now)
        self.assertIn("already acted on", eng.entry_blocker(sig, eng.cfg(), fake.now))

    def test_kill_switch_flattens(self):
        eng, fake = make()
        enter(eng, fake, 1)
        eng.kill()
        self.assertEqual(fake.pos, 0)
        self.assertFalse(eng.enabled)
        self.assertIn(("cancel_all", 27), fake.calls)
        self.assertEqual(eng.store.trades("testnet")[0]["exit_reason"], "MANUAL")

    def test_margin_caps_lots(self):
        eng, fake = make(wallet_usd=5.0)          # tiny wallet: ₹425
        msg = enter(eng, fake, 1)
        t = eng.store.open_trade("testnet")
        per_lot_margin = 60000 * 0.001 * 85 / 10
        if t:
            self.assertLessEqual(t["lots"] * per_lot_margin, 425)
        else:
            self.assertIn("lot size is 0", msg)

    def test_bracket_self_test(self):
        eng, fake = make()
        eng.enabled = False
        res = eng.test_bracket()
        self.assertTrue(res["ok"], res["steps"])
        self.assertEqual(fake.pos, 0)


if __name__ == "__main__":
    unittest.main()
