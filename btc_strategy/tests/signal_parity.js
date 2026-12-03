// Compare the page's live-signal indicators (web/engine.js liveSignal) with core/indicators.py
// on the stored 4H candles.
const fs = require("fs");
const path = require("path");
const { execFileSync } = require("child_process");
const root = path.join(__dirname, "..");
const E = require(path.join(root, "web", "engine.js"));
const csv = path.join(process.env.BTC_DATA_DIR || path.join(root, "data"), "BTCUSDT_4h.csv");
const lines = fs.readFileSync(csv, "utf8").trim().split(/\r?\n/).slice(1);
const all = lines.map(l => { const p = l.split(","); return { t: Date.parse(p[0]), h: +p[2], l: +p[3], c: +p[4] }; });
const prm = { look: 40, ema_n: 200, adx_min: 20 };
const code = "import json;from core.data import load;from core.indicators import ema,atr,adx;d=load('4h');" +
  "f=lambda s:[None if x!=x else x for x in s.tolist()];print(json.dumps(dict(ema=f(ema(d.close,200)),atr=f(atr(d)),adx=f(adx(d)))))";
const py = JSON.parse(execFileSync(process.env.PYTHON || "python", ["-c", code], { cwd: root, maxBuffer: 1 << 26 }).toString());
let maxErr = 0, checked = 0;
for (let n = 1500; n <= all.length; n += 37) {
  const s = E.liveSignal(all.slice(0, n), prm);
  const i = n - 1;
  maxErr = Math.max(maxErr, Math.abs(s.ema - py.ema[i]) / py.ema[i], Math.abs(s.atr - py.atr[i]) / py.atr[i], Math.abs(s.adx - py.adx[i]) / py.adx[i]);
  checked++;
}
const s = E.liveSignal(all, prm);
const ok = maxErr < 1e-9;
console.log(ok ? "OK  " : "FAIL", "bars checked:", checked, "max relative error:", maxErr.toExponential(2));
console.log("last bar", new Date(s.time).toISOString(), "signal", s.signal, "ATR", s.atr.toFixed(1), "ADX", s.adx.toFixed(1));
process.exit(ok ? 0 : 1);
