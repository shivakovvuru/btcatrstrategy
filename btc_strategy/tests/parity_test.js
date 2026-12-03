// Compare the browser engine (web/engine.js) with the Python backtest
// (results/tests/parity_expected.json, written by: python -m tests.parity_expected).
const fs = require("fs");
const path = require("path");
const root = path.join(__dirname, "..");
const E = require(path.join(root, "web", "engine.js"));
const data = JSON.parse(fs.readFileSync(path.join(root, "results", "inr", "candidates.json")));
const expected = JSON.parse(fs.readFileSync(path.join(root, "results", "tests", "parity_expected.json")));
let fail = 0;
for (const exp of expected) {
  const r = E.simulate(data.cands[exp.variant], exp.opts);
  const s = E.summary(r.trades, exp.opts.capital);
  const ok = s.trades === exp.trades && Math.abs(s.net_inr - exp.net_inr) < 0.01 && Math.abs(s.max_dd_pct - exp.max_dd_pct) < 1e-6;
  if (!ok) fail++;
  console.log(ok ? "OK  " : "FAIL", exp.variant.padEnd(10), "| js:", s.trades, s.net_inr.toFixed(2), s.max_dd_pct.toFixed(4), "| py:", exp.trades, exp.net_inr.toFixed(2), exp.max_dd_pct.toFixed(4));
}
console.log(fail ? `${fail} case(s) FAILED` : `all ${expected.length} cases match`);
process.exit(fail ? 1 : 0);
