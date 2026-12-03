"""Settings: secrets come from .env (never from the web UI); trading settings are stored in
data/settings.json and can be edited from the dashboard within safe limits."""
import json
import os
import threading
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("ALGO_DATA_DIR") or ROOT / "data")        # overridable for tests
DATA.mkdir(parents=True, exist_ok=True)
ENV_FILE = Path(os.environ.get("ALGO_ENV_FILE") or ROOT / ".env")
load_dotenv(ENV_FILE)

BASE_URLS = {"live": "https://api.india.delta.exchange", "testnet": "https://cdn-ind.testnet.deltaex.org"}

# Strategy parameters: the tested values. Shown in the UI but deliberately not editable there.
STRATEGY = dict(timeframe="4h", lookback=40, ema_len=200, adx_len=14, adx_min=20.0,
                atr_len=14, atr_mult=2.0, rr=3.0)

# Editable trading settings: (default, min, max, description)
FIELDS = {
    "symbol":              ("BTCUSD", None, None, "Delta India product symbol"),
    "capital_inr":         (50000.0, 1000.0, 1e8, "Capital allocated to this bot (₹)"),
    "daily_risk_pct":      (2.0, 0.1, 5.0, "Max loss per IST day (% of capital)"),
    "max_losses_per_day":  (1, 1, 5, "Losing trades allowed per day; risk per trade = daily risk ÷ this"),
    "fx":                  (85.0, 50.0, 150.0, "USD → INR rate used by Delta India"),
    "fee_pct":             (0.059, 0.0, 0.5, "Fee per side % (0.05% taker + 18% GST)"),
    "slippage_pct":        (0.02, 0.0, 1.0, "Expected slippage per market order %"),
    "leverage":            (10, 1, 100, "Leverage set on Delta before each entry"),
    "max_notional_x":      (20.0, 1.0, 100.0, "Max position notional as a multiple of capital"),
    "include_costs":       (True, None, None, "Include fees + slippage in lot sizing"),
    "compounding":         (True, None, None, "Size on capital + realised bot P&L"),
    "cap_to_wallet":       (True, None, None, "Never size above the actual wallet balance (live/testnet)"),
    "stop_trigger":        ("last_traded_price", None, None, "SL/TP trigger: last_traded_price or mark_price"),
    "entry_delay_sec":     (20, 5, 600, "Seconds after the 4H close before evaluating"),
    "max_entry_age_min":   (30, 1, 239, "Ignore a signal if this many minutes have passed since the candle closed"),
    "monitor_sec":         (20, 5, 300, "How often the open position is checked"),
}
CHOICES = {"stop_trigger": ["last_traded_price", "mark_price"]}


def env(name, default=""):
    return os.environ.get(name, default).strip()


def api_keys(mode):
    """(key, secret) for 'live' or 'testnet' from .env; ('', '') if missing."""
    if mode == "live":
        return env("DELTA_API_KEY"), env("DELTA_API_SECRET")
    if mode == "testnet":
        return env("DELTA_TESTNET_API_KEY"), env("DELTA_TESTNET_API_SECRET")
    return "", ""


def live_allowed():
    return env("ALLOW_LIVE_TRADING").lower() in ("yes", "true", "1")


# ------------------------------------------------------------- .env writers (used by the dashboard)
KEY_VARS = {"live": ("DELTA_API_KEY", "DELTA_API_SECRET"), "testnet": ("DELTA_TESTNET_API_KEY", "DELTA_TESTNET_API_SECRET")}
_env_lock = threading.Lock()


def _check_credential(name, v):
    v = (v or "").strip()
    if not (8 <= len(v) <= 200) or not all(ch.isalnum() or ch in "-_" for ch in v):
        raise ValueError(f"{name} looks invalid (expected 8-200 letters/digits, no spaces)")
    return v


def set_env_var(name, value):
    from dotenv import set_key, unset_key
    with _env_lock:
        ENV_FILE.touch(exist_ok=True)
        if value is None:
            unset_key(str(ENV_FILE), name)
            os.environ.pop(name, None)
        else:
            set_key(str(ENV_FILE), name, value, quote_mode="never")
            os.environ[name] = value


def save_keys(mode, key, secret):
    if mode not in KEY_VARS:
        raise ValueError("environment must be live or testnet")
    k, s = _check_credential("API key", key), _check_credential("API secret", secret)
    set_env_var(KEY_VARS[mode][0], k)
    set_env_var(KEY_VARS[mode][1], s)


def remove_keys(mode):
    if mode not in KEY_VARS:
        raise ValueError("environment must be live or testnet")
    for v in KEY_VARS[mode]:
        set_env_var(v, None)


def set_live_allowed(on):
    set_env_var("ALLOW_LIVE_TRADING", "yes" if on else "no")


def mask(s):
    return "" if not s else (s[:4] + "…" + s[-3:] if len(s) > 10 else "set")


class Settings:
    """Thread-safe settings store backed by data/settings.json."""

    def __init__(self, path=DATA / "settings.json"):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.values = {k: v[0] for k, v in FIELDS.items()}
        if self.path.exists():
            try:
                self.values.update(self.validate(json.loads(self.path.read_text()), partial=True))
            except (ValueError, json.JSONDecodeError):
                pass

    def get(self, k):
        with self.lock:
            return self.values[k]

    def all(self):
        with self.lock:
            return dict(self.values)

    @staticmethod
    def validate(data, partial=False):
        out = {}
        for k, raw in data.items():
            if k not in FIELDS:
                continue
            default, lo, hi, _ = FIELDS[k]
            if isinstance(default, bool):
                v = raw if isinstance(raw, bool) else str(raw).lower() in ("1", "true", "yes", "on")
            elif isinstance(default, int):
                v = int(float(raw))
            elif isinstance(default, float):
                v = float(raw)
            else:
                v = str(raw).strip()
            if lo is not None and not (lo <= v <= hi):
                raise ValueError(f"{k} must be between {lo} and {hi}")
            if k in CHOICES and v not in CHOICES[k]:
                raise ValueError(f"{k} must be one of {CHOICES[k]}")
            out[k] = v
        return out

    def update(self, data):
        clean = self.validate(data, partial=True)
        with self.lock:
            self.values.update(clean)
            self.path.write_text(json.dumps(self.values, indent=1))
        return clean
