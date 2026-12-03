"""Position sizing, SL/TP levels, P&L and the daily loss limit (same formulas as the backtest)."""
import math
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))


def ist_day(ts):
    return datetime.fromtimestamp(ts, IST).date().isoformat()


def round_tick(price, tick):
    return round(round(price / tick) * tick, 8) if tick else price


def size_trade(capital_inr, entry, stop_dist, s, contract_value=0.001):
    """Lots (contracts) so that the loss at the stop, incl. fees + slippage, stays within the risk budget."""
    risk_pct = s["daily_risk_pct"] / s["max_losses_per_day"]
    risk_inr = capital_inr * risk_pct / 100
    fee, slip = s["fee_pct"] / 100, s["slippage_pct"] / 100
    price_risk_usd = stop_dist * contract_value
    cost_usd = entry * contract_value * (2 * fee + slip)
    per_lot_usd = price_risk_usd + (cost_usd if s["include_costs"] else 0.0)
    by_risk = math.floor(risk_inr / (per_lot_usd * s["fx"])) if per_lot_usd > 0 else 0
    by_cap = math.floor(capital_inr * s["max_notional_x"] / (entry * contract_value * s["fx"]))
    lots = max(0, min(by_risk, by_cap))
    notional_inr = lots * contract_value * entry * s["fx"]
    return dict(lots=lots, risk_pct=risk_pct, risk_inr=risk_inr, by_risk=by_risk, by_cap=by_cap,
                per_lot_inr=per_lot_usd * s["fx"], loss_at_sl_inr=lots * (price_risk_usd + cost_usd) * s["fx"],
                notional_inr=notional_inr, margin_inr=notional_inr / max(1, s["leverage"]))


def levels(entry, side, stop_dist, rr, tick=0.0):
    sl = round_tick(entry - side * stop_dist, tick)
    tp = round_tick(entry + side * stop_dist * rr, tick)
    return sl, tp


def pnl_inr(side, entry, exit_px, lots, s, contract_value=0.001):
    q = lots * contract_value
    fee = s["fee_pct"] / 100
    return (side * (exit_px - entry) * q - (entry + exit_px) * q * fee) * s["fx"]


def daily_block(trades_today, day_start_equity, s):
    """trades_today: closed trades ENTERED on the current IST day (same rule as the backtest).
    Returns (blocked, reason)."""
    losses = sum(1 for t in trades_today if (t["pnl_inr"] or 0) < 0)
    day_pnl = sum(t["pnl_inr"] or 0 for t in trades_today)
    limit = -day_start_equity * s["daily_risk_pct"] / 100
    if losses >= s["max_losses_per_day"]:
        return True, f"{losses} losing trade(s) today (limit {s['max_losses_per_day']})"
    if trades_today and day_pnl <= limit + 1e-9:
        return True, f"day P&L ₹{day_pnl:,.0f} reached the daily limit ₹{limit:,.0f}"
    return False, ""
