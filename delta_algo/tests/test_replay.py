"""The engine's own decision code, replayed over 2 years of Binance candles, must reproduce the
backtest (btc_strategy) trade for trade: 78 trades, +₹25,200 with ₹50,000 and 2% risk."""
import unittest

from algo.engine import replay
from algo.store import Store
from tests.helpers import DEFAULTS, HAVE_BT, backtest_candidates, backtest_module, binance


@unittest.skipUnless(HAVE_BT, "btc_strategy project with data not found next to delta_algo")
class ReplayMatchesBacktest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        engine_inr, _, config = backtest_module()
        cls.bt_trades, _ = engine_inr.simulate(backtest_candidates("ATR_fixed"))
        store = Store(":memory:")
        replay(binance("4h"), binance("5m"), DEFAULTS, int(config.START.timestamp()), int(config.END.timestamp()), store)
        cls.trades = [t for t in reversed(store.trades("paper")) if t["status"] == "closed"]

    def test_same_trades(self):
        self.assertEqual(len(self.trades), len(self.bt_trades))
        for a, (_, b) in zip(self.trades, self.bt_trades.iterrows()):
            self.assertEqual(a["entry_time"], b.et)
            self.assertEqual(a["side"], b.side)
            self.assertEqual(a["lots"], b.lots)
            self.assertEqual(a["exit_reason"], b.reason)
            self.assertAlmostEqual(a["entry_price"], b.entry, delta=0.02)

    def test_same_pnl(self):
        net = sum(t["pnl_inr"] for t in self.trades)
        self.assertAlmostEqual(net, self.bt_trades.pnl.sum(), delta=5)       # paise-level rounding only
        wins = sum(1 for t in self.trades if t["pnl_inr"] > 0)
        self.assertEqual(wins, int((self.bt_trades.pnl > 0).sum()))
        print(f"\n  replay: {len(self.trades)} trades, {wins} wins, net ₹{net:,.2f} | backtest net ₹{self.bt_trades.pnl.sum():,.2f}")


if __name__ == "__main__":
    unittest.main()
