"""One command to run the project. From the btc_strategy folder:

    python run.py            # = all: backtest -> build page -> tests (uses existing data)
    python run.py update     # download fresh candles, then all
    python run.py data       # download candles only (data/)
    python run.py backtest   # INR backtests -> results/inr/candidates.json
    python run.py build      # build btc_strategy.html
    python run.py test       # parity tests + headless page check
    python run.py research   # optional research / analysis scripts (slow, ~10 min)
"""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = sys.executable

STEPS = {
    "data": [["-m", "pipeline.fetch_data"], ["-m", "pipeline.fetch_5m"]],
    "backtest": [["-m", "pipeline.inr_backtest"], ["-m", "pipeline.trail_backtest"]],
    "build": [["-m", "pipeline.build_html"]],
    "test": [["-m", "tests.parity_expected"], ["node", "tests/parity_test.js"],
             ["node", "tests/signal_parity.js"], ["-m", "tests.render_check"]],
    "research": [["-m", f"research.{m}"] for m in
                 ["usd_grid", "usd_robustness", "usd_final_backtest", "monte_carlo_inr", "trail_checks",
                  "pine_reference", "exit_resolution", "exit_resolution_diff", "exit_resolution_capital"]],
}
STEPS["all"] = STEPS["backtest"] + STEPS["build"] + STEPS["test"]
STEPS["update"] = STEPS["data"] + STEPS["all"]


def run(step):
    if step[0] == "node":
        if not shutil.which("node"):
            print("  SKIP (Node.js not installed):", " ".join(step))
            return 0
        cmd = step
    else:
        cmd = [PY] + step
    label = " ".join(step)
    print(f"\n=== {label} ===", flush=True)
    t0 = time.time()
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHON=PY)
    rc = subprocess.run(cmd, cwd=ROOT, env=env).returncode
    print(f"--- {label}: {'ok' if rc == 0 else f'FAILED (exit {rc})'} in {time.time() - t0:.0f}s", flush=True)
    return rc


if __name__ == "__main__":
    task = sys.argv[1] if len(sys.argv) > 1 else "all"
    if task not in STEPS:
        print(__doc__)
        sys.exit(2)
    failed = [" ".join(s) for s in STEPS[task] if run(s) != 0]
    print("\nRESULT:", "all steps passed" if not failed else "failed: " + ", ".join(failed))
    sys.exit(1 if failed else 0)
