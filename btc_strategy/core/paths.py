"""All file locations in one place. Set BTC_DATA_DIR to read/write candles somewhere else."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("BTC_DATA_DIR", ROOT / "data"))
WEB = ROOT / "web"
RESULTS = ROOT / "results"
RESULTS_USD = RESULTS / "usd"        # original USD research outputs
RESULTS_INR = RESULTS / "inr"        # INR backtest outputs used by the HTML page
RESULTS_TESTS = RESULTS / "tests"    # parity data and page screenshot
CANDIDATES = RESULTS_INR / "candidates.json"
HTML_OUT = ROOT / "btc_strategy.html"

for _d in (DATA, RESULTS_USD, RESULTS_INR, RESULTS_TESTS):
    _d.mkdir(parents=True, exist_ok=True)
