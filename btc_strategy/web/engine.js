// Backtest + sizing engine shared by btc_strategy.html and tests/parity_test.js.
// Mirrors simulate()/summary() in core/engine_inr.py.
(function (root) {
  const LOT = 0.001;
  const IST = 19800; // UTC+5:30 in seconds
  const Y2_START = 1764547200; // 2025-12-01 00:00 UTC

  function istDay(sec) {
    return new Date((sec + IST) * 1000).toISOString().slice(0, 10);
  }

  // cands: [entryTimeSec, side(1|-1), entry, stopDist, exitPrice, exitTimeSec, reason]
  function simulate(cands, o) {
    const perTrade = o.dailyRisk / o.maxLosses;
    let equity = o.capital, busy = -1;
    let day = null, dayStart = o.capital, dayPnl = 0, dayLosses = 0;
    const trades = [];
    let skippedDaily = 0;
    for (const c of cands) {
      const [et, side, entry, sd, exitPx, xt, reason] = c;
      if (et <= busy) continue;
      const d = istDay(et);
      if (d !== day) { day = d; dayStart = equity; dayPnl = 0; dayLosses = 0; }
      if (dayLosses >= o.maxLosses || dayPnl <= -dayStart * o.dailyRisk / 100 + 1e-9) { skippedDaily++; continue; }
      const base = o.compounding ? equity : o.capital;
      const riskInr = base * perTrade / 100;
      const perLotUsd = sd * LOT + (o.includeCosts ? entry * LOT * (2 * o.fee + o.slip) : 0);
      let lots = Math.floor(riskInr / (perLotUsd * o.fx));
      lots = Math.min(lots, Math.floor(base * o.maxLev / (entry * LOT * o.fx)));
      if (lots <= 0) continue;
      const q = lots * LOT;
      const pnl = (side * (exitPx - entry) * q - (entry + exitPx) * q * o.fee) * o.fx;
      trades.push({ et, xt, side, entry, sd, exit: exitPx, reason, lots, riskInr, pnl, R: pnl / riskInr, eqBefore: equity });
      equity += pnl;
      dayPnl += pnl;
      if (pnl < 0) dayLosses++;
      busy = xt;
    }
    return { trades, equity, skippedDaily };
  }

  function summary(trades, capital) {
    const n = trades.length;
    if (!n) return { trades: 0 };
    let eq = capital, peak = capital, dd = 0, streak = 0, best = 0;
    let wSum = 0, lSum = 0, wR = 0, lR = 0, w = 0, l = 0, Rs = 0, lots = 0, minL = Infinity, maxL = 0, hold = 0;
    for (const t of trades) {
      eq += t.pnl; peak = Math.max(peak, eq); dd = Math.min(dd, eq / peak - 1);
      if (t.pnl > 0) { w++; wSum += t.pnl; wR += t.R; streak = 0; }
      else { l++; lSum += t.pnl; lR += t.R; streak++; best = Math.max(best, streak); }
      Rs += t.R; lots += t.lots; minL = Math.min(minL, t.lots); maxL = Math.max(maxL, t.lots);
      hold += (t.xt - t.et) / 3600;
    }
    const net = wSum + lSum;
    return {
      trades: n, wins: w, losses: l, win_rate: w / n * 100,
      avg_win_R: w ? wR / w : 0, avg_loss_R: l ? lR / l : 0, expectancy_R: Rs / n,
      pf: l ? wSum / -lSum : null, net_inr: net, ret_pct: net / capital * 100,
      max_dd_pct: dd * 100, max_loss_streak: best, avg_lots: lots / n, min_lots: minL, max_lots: maxL,
      avg_hold_h: hold / n, final_equity: capital + net,
    };
  }

  function yearly(trades) {
    const out = [{ label: "Year 1 (Dec 2024 – Nov 2025)", t: [] }, { label: "Year 2 (Dec 2025 – Nov 2026)", t: [] }];
    for (const t of trades) out[t.et < Y2_START ? 0 : 1].t.push(t);
    return out.map(y => {
      const pnl = y.t.reduce((a, t) => a + t.pnl, 0);
      const start = y.t.length ? y.t[0].eqBefore : 0;
      const wins = y.t.filter(t => t.pnl > 0).length;
      return { label: y.label, n: y.t.length, wins, pnl, pct: start ? pnl / start * 100 : 0 };
    });
  }

  // Lot sizing for a single planned trade (used by the calculator).
  function sizeTrade(p) {
    const perTradePct = p.dailyRisk / p.maxLosses;
    const riskInr = p.capital * perTradePct / 100;
    const priceRiskUsd = p.stopDist * LOT;
    const costUsd = p.entry * LOT * (2 * p.fee + p.slip);
    const sizingUsd = priceRiskUsd + (p.includeCosts ? costUsd : 0);
    const riskLots = sizingUsd > 0 ? Math.floor(riskInr / (sizingUsd * p.fx)) : 0;
    const levLots = Math.floor(p.capital * p.maxLev / (p.entry * LOT * p.fx));
    const lots = Math.max(0, Math.min(riskLots, levLots));
    const qty = lots * LOT;
    const notionalUsd = qty * p.entry;
    const s = p.side;
    const stop = p.entry - s * p.stopDist;
    const target = p.entry + s * p.stopDist * p.rr;
    const lossInr = lots * (priceRiskUsd + costUsd) * p.fx;
    const tpFeesUsd = (p.entry + target) * qty * p.fee + p.entry * qty * p.slip;
    const profitInr = (qty * p.stopDist * p.rr - tpFeesUsd) * p.fx;
    return {
      perTradePct, riskInr, priceRiskUsd, costUsd, sizingUsd, riskLots, levLots, lots, qty,
      notionalUsd, notionalInr: notionalUsd * p.fx, effLev: notionalUsd * p.fx / p.capital,
      marginInr: notionalUsd * p.fx / p.leverage, stop, target, lossInr, profitInr,
      lossPct: lossInr / p.capital * 100, netRR: lossInr > 0 ? profitInr / lossInr : 0,
      costShare: (priceRiskUsd + costUsd) > 0 ? costUsd / (priceRiskUsd + costUsd) * 100 : 0,
      liq: p.entry * (1 - s / p.leverage),
      liqBeforeStop: p.stopDist >= p.entry / p.leverage,
    };
  }

  // ---- indicators for live signal (match indicators.py: pandas ewm adjust=False) ----
  function ewm(arr, alpha) {
    const out = new Array(arr.length);
    let prev = NaN;
    for (let i = 0; i < arr.length; i++) {
      const x = arr[i];
      if (Number.isNaN(x)) { out[i] = prev; continue; }
      prev = Number.isNaN(prev) ? x : alpha * x + (1 - alpha) * prev;
      out[i] = prev;
    }
    return out;
  }
  function liveSignal(bars, prm) {
    const h = bars.map(b => b.h), l = bars.map(b => b.l), c = bars.map(b => b.c);
    const n = bars.length;
    const ema = ewm(c, 2 / (prm.ema_n + 1));
    const tr = c.map((_, i) => i === 0 ? h[i] - l[i] : Math.max(h[i] - l[i], Math.abs(h[i] - c[i - 1]), Math.abs(l[i] - c[i - 1])));
    const atr = ewm(tr, 1 / 14);
    const pdm = [], mdm = [];
    for (let i = 0; i < n; i++) {
      const up = i ? h[i] - h[i - 1] : NaN, dn = i ? l[i - 1] - l[i] : NaN;
      pdm.push(up > dn && up > 0 ? up : 0);
      mdm.push(dn > up && dn > 0 ? dn : 0);
    }
    const sp = ewm(pdm, 1 / 14), sm = ewm(mdm, 1 / 14);
    const dx = sp.map((_, i) => { const p = 100 * sp[i] / atr[i], m = 100 * sm[i] / atr[i]; return 100 * Math.abs(p - m) / (p + m); });
    const adx = ewm(dx.map(v => Number.isFinite(v) ? v : NaN), 1 / 14);
    const i = n - 1;
    const hh = Math.max(...h.slice(i - prm.look, i)), ll = Math.min(...l.slice(i - prm.look, i));
    const long = c[i] > hh && c[i] > ema[i] && adx[i] >= prm.adx_min;
    const short = c[i] < ll && c[i] < ema[i] && adx[i] >= prm.adx_min;
    return { time: bars[i].t, close: c[i], ema: ema[i], atr: atr[i], adx: adx[i], hh, ll, signal: long ? "LONG" : short ? "SHORT" : "NONE" };
  }

  const api = { LOT, simulate, summary, yearly, sizeTrade, liveSignal, istDay };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.BTE = api;
})(this);
