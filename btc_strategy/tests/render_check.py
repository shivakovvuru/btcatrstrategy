"""Open btc_strategy.html in headless Microsoft Edge (or Chrome), read the rendered numbers,
compare them with the Python backtest, and save a screenshot to results/tests/page.png.
Skips (exit 0) if no Chromium browser is installed."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from core.paths import HTML_OUT, CANDIDATES, RESULTS_TESTS
from core.engine_inr import simulate, summary

CANDIDATE_BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    shutil.which("msedge") or "", shutil.which("chrome") or "", shutil.which("google-chrome") or "",
]


def browser():
    return next((b for b in CANDIDATE_BROWSERS if b and Path(b).exists()), None)


def strip(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s)).strip()


if __name__ == "__main__":
    exe = browser()
    if not exe:
        print("SKIP no Edge/Chrome found")
        sys.exit(0)
    url = HTML_OUT.resolve().as_uri()
    base = [exe, "--headless=new", "--disable-gpu", "--virtual-time-budget=6000"]
    dom = subprocess.run(base + ["--dump-dom", url], capture_output=True, timeout=120).stdout.decode("utf-8", "replace")
    shot = RESULTS_TESTS / "page.png"
    subprocess.run(base + ["--window-size=1400,2000", f"--screenshot={shot}", url], capture_output=True, timeout=120)

    def val(i):
        m = re.search(r'id="' + i + r'"[^>]*>([^<]*)<', dom)
        return m.group(1) if m else None

    kpis = strip(re.search(r'id="btKpis"[^>]*>(.*?)</section>', dom, re.S).group(1)) if 'id="btKpis"' in dom else ""
    t, _ = simulate(json.load(open(CANDIDATES))["cands"]["ATR_fixed"])
    s = summary(t, 50_000)
    checks = {
        "lots shown": val("kLots") not in (None, "", "–"),
        "backtest title": "2 × ATR(14) stop, Fixed 1:3" in (val("btTitle") or ""),
        f"trades = {s['trades']}": f"Trades {s['trades']}" in kpis,
        f"win rate = {s['win_rate']}%": f"Win rate {s['win_rate']}%" in kpis,
        f"return = +{s['ret_pct']}%": f"+{s['ret_pct']}%" in kpis,
        "comparison grid rendered": dom.count('data-m="swing"') >= 8,
        "trade log rendered": dom.count('class="pill') >= s["trades"],
        "screenshot saved": shot.exists() and shot.stat().st_size > 10_000,
    }
    for k, ok in checks.items():
        print("OK  " if ok else "FAIL", k)
    print("page lots:", val("kLots"), "| loss at SL:", val("kLoss"), "| screenshot:", shot)
    sys.exit(0 if all(checks.values()) else 1)
