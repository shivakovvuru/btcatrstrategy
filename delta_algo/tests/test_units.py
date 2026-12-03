"""Signature (Delta docs test vector), lot sizing (numbers from the HTML page) and signal parity."""
import unittest

import numpy as np

from algo import risk
from algo.delta_client import DeltaClient, sign
from algo.settings import STRATEGY, Settings
from algo.strategy import compute
from tests.helpers import DEFAULTS, HAVE_BT, backtest_module, binance


class Signature(unittest.TestCase):
    def test_docs_vector(self):
        # Message and secret from docs.delta.exchange "Signing a Message". Expected value computed with the
        # docs' own command (openssl dgst -sha256 -hmac ...) and cross-checked with .NET HMACSHA256.
        # (The hex printed in the docs, ad767fea..., does not match their own command.)
        secret = "7b6f39dcf660ec1c7c664f612c60410a2bd0c258416b498bf0311f94228f"
        self.assertEqual(sign(secret, "GET1542110948/v2/orders?product_id=1&state=open"),
                         "4e38dda3e6477092f360ba70399266d8145630b22bcc34c0ec7f804d5746877a")

    def test_prehash_format(self):
        c = DeltaClient("live")
        self.assertEqual(c.prehash("GET", "1542110948", "/v2/orders", "product_id=1&state=open", ""),
                         "GET1542110948/v2/orders?product_id=1&state=open")
        self.assertEqual(c.prehash("POST", "1", "/v2/orders", "", '{"a":1}'), 'POST1/v2/orders{"a":1}')


class Sizing(unittest.TestCase):
    def test_atr_stop_example(self):            # README / page: ₹50,000, 2%, 1961 pts @ 60,486 -> 5 lots
        z = risk.size_trade(50000, 60486, 1961, DEFAULTS)
        self.assertEqual(z["lots"], 5)
        self.assertAlmostEqual(z["per_lot_inr"], 173.78, delta=0.01)
        self.assertAlmostEqual(z["loss_at_sl_inr"], 869, delta=1)

    def test_300_point_example(self):           # page: 300 pts -> 30 lots
        self.assertEqual(risk.size_trade(50000, 60486, 300, DEFAULTS)["lots"], 30)

    def test_levels_1_to_3(self):
        sl, tp = risk.levels(60000, 1, 2000, 3.0, 0.5)
        self.assertEqual((sl, tp), (58000, 66000))
        sl, tp = risk.levels(60000, -1, 2000, 3.0, 0.5)
        self.assertEqual((sl, tp), (62000, 54000))

    def test_daily_block(self):
        s = DEFAULTS
        self.assertFalse(risk.daily_block([], 50000, s)[0])
        self.assertTrue(risk.daily_block([dict(pnl_inr=-900)], 50000, s)[0])
        self.assertFalse(risk.daily_block([dict(pnl_inr=2500)], 50000, s)[0])

    def test_settings_validation(self):
        st = Settings(path=__import__("pathlib").Path(__import__("tempfile").mkdtemp()) / "s.json")
        with self.assertRaises(ValueError):
            st.update({"daily_risk_pct": 50})
        with self.assertRaises(ValueError):
            st.update({"stop_trigger": "foo"})
        self.assertEqual(st.update({"capital_inr": "75000"})["capital_inr"], 75000.0)


@unittest.skipUnless(HAVE_BT, "btc_strategy data not found")
class SignalParity(unittest.TestCase):
    def test_signals_match_backtest(self):
        _, signals, config = backtest_module()
        import pandas as pd
        df = binance("4h")
        ours = compute(df, STRATEGY)
        bdf = pd.read_csv(__import__("tests.helpers", fromlist=["BT"]).BT / "data" / "BTCUSDT_4h.csv", index_col="time", parse_dates=True)
        L, S, sd = signals.sig_breakout(bdf, **config.PARAMS)
        self.assertTrue(np.array_equal(ours.long.to_numpy(), L))
        self.assertTrue(np.array_equal(ours.short.to_numpy(), S))
        self.assertTrue(np.allclose(ours.stop_dist.to_numpy(), sd, equal_nan=True))


if __name__ == "__main__":
    unittest.main()
