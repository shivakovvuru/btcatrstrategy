"""End-to-end test of the running web app (uses a temporary data folder and .env, never your real ones).
Talks to Delta's real public API; API-key checks use deliberately fake keys (read-only calls)."""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
PW = "test-password-123"
FAKE_KEY, FAKE_SECRET = "FakeKey0123456789abcdef", "FakeSecret0123456789abcdefghijklmnopqrstuv"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class WebApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="algo_web_"))
        (cls.tmp / ".env").write_text(f"DASHBOARD_PASSWORD={PW}\nALLOW_LIVE_TRADING=no\n", encoding="utf-8")
        cls.port = free_port()
        env = dict(os.environ, ALGO_DATA_DIR=str(cls.tmp / "data"), ALGO_ENV_FILE=str(cls.tmp / ".env"), PYTHONIOENCODING="utf-8")
        for k in ("DELTA_API_KEY", "DELTA_API_SECRET", "DELTA_TESTNET_API_KEY", "DELTA_TESTNET_API_SECRET", "DASHBOARD_PASSWORD"):
            env.pop(k, None)
        cls.log = open(cls.tmp / "server.log", "w", encoding="utf-8")
        cls.proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "web.app:app", "--host", "127.0.0.1", "--port", str(cls.port), "--log-level", "warning"],
                                    cwd=ROOT, env=env, stdout=cls.log, stderr=subprocess.STDOUT)
        cls.base = f"http://127.0.0.1:{cls.port}"
        for _ in range(60):
            try:
                requests.get(cls.base + "/login", timeout=1)
                break
            except requests.RequestException:
                time.sleep(0.5)
        cls.s = requests.Session()
        cls.H = {"X-Requested-With": "algo"}

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(10)
        cls.log.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def post(self, path, body=None, headers=None):
        return self.s.post(self.base + path, json=body or {}, headers=self.H if headers is None else headers, timeout=60)

    def login(self):
        r = self.s.post(self.base + "/api/login", json={"password": PW}, timeout=10)
        self.assertEqual(r.status_code, 200)

    # ------------------------------------------------------------------ tests
    def test_1_auth(self):
        r = requests.get(self.base + "/", allow_redirects=False, timeout=10)
        self.assertEqual(r.status_code, 303)
        self.assertEqual(requests.get(self.base + "/api/status", timeout=10).status_code, 401)
        self.assertEqual(requests.post(self.base + "/api/login", json={"password": "wrong"}, timeout=10).status_code, 401)
        self.login()
        self.assertEqual(self.s.get(self.base + "/", timeout=10).status_code, 200)
        self.assertEqual(self.post("/api/bot", {"on": True}, headers={}).status_code, 403)   # CSRF header required

    def test_2_status_paper(self):
        self.login()
        st = self.s.get(self.base + "/api/status", timeout=30).json()
        self.assertEqual(st["mode"], "paper")
        self.assertIsNone(st.get("setup_error"))
        self.assertEqual(st["product"]["symbol"], "BTCUSD")
        self.assertEqual(st["product"]["contract_value"], 0.001)

    def test_3_key_check_and_save(self):
        self.login()
        for env in ("live", "testnet"):
            r = self.post("/api/keys/test", {"env": env, "key": FAKE_KEY, "secret": FAKE_SECRET}).json()
            self.assertFalse(r["ok"])
            items = {c["item"]: c for c in r["checks"]}
            if r.get("unavailable"):
                self.assertIn("temporarily unavailable", items["Delta API reachable"]["detail"])
                print(f"\n  note: Delta {env} is down right now (HTTP 5xx) – reported clearly to the user")
                continue
            self.assertTrue(items["Delta API reachable"]["ok"])
            self.assertIn("Key not found", items["Key, secret, IP & Trading permission"]["detail"])
        self.assertEqual(self.post("/api/keys/save", {"env": "testnet", "key": "bad key!", "secret": "x"}).status_code, 400)
        self.assertEqual(self.post("/api/keys/save", {"env": "testnet", "key": FAKE_KEY, "secret": FAKE_SECRET}).status_code, 200)
        k = self.s.get(self.base + "/api/keys", timeout=10).json()
        self.assertTrue(k["testnet"]["saved"])
        self.assertFalse(k["live"]["saved"])
        env_text = (self.tmp / ".env").read_text(encoding="utf-8")
        self.assertIn(f"DELTA_TESTNET_API_SECRET={FAKE_SECRET}", env_text)
        # the secret (and full key) must never be sent to the browser
        for path in ("/api/keys", "/api/status"):
            body = self.s.get(self.base + path, timeout=30).text
            self.assertNotIn(FAKE_SECRET, body)
            self.assertNotIn(FAKE_KEY, body)
        r = self.post("/api/keys/test", {"env": "testnet"}).json()          # saved keys
        self.assertFalse(r["ok"])

    def test_4_modes_and_guards(self):
        self.login()
        r = self.post("/api/mode", {"mode": "live", "confirm": "LIVE"})
        self.assertEqual(r.status_code, 400)                                  # no live key + live not allowed
        self.assertEqual(self.post("/api/live-allowed", {"allow": True, "confirm": "nope"}).status_code, 400)
        testnet_up = requests.get("https://cdn-ind.testnet.deltaex.org/v2/products/BTCUSD",
                                  headers={"User-Agent": "test"}, timeout=15).status_code == 200
        if testnet_up:
            r = self.post("/api/mode", {"mode": "testnet"})
            self.assertEqual(r.status_code, 200, r.text)
            st = self.s.get(self.base + "/api/status", timeout=30).json()
            self.assertEqual(st["mode"], "testnet")
            self.assertEqual(st["product"]["id"], 84)                         # testnet BTCUSD id
            self.assertEqual(self.post("/api/keys/delete", {"env": "testnet"}).status_code, 400)   # in use
            self.assertEqual(self.post("/api/mode", {"mode": "paper"}).status_code, 200)
        else:
            print("\n  note: Delta testnet down – skipped the switch-to-testnet step")
        self.assertEqual(self.post("/api/keys/delete", {"env": "testnet"}).status_code, 200)
        self.assertFalse(self.s.get(self.base + "/api/keys", timeout=10).json()["testnet"]["saved"])
        self.assertEqual(self.post("/api/kill", {"confirm": "no"}).status_code, 400)
        self.assertEqual(self.post("/api/settings", {"daily_risk_pct": 99}).status_code, 400)
        self.assertEqual(self.post("/api/settings", {"capital_inr": 60000}).json()["settings"]["capital_inr"], 60000.0)
        self.post("/api/settings", {"capital_inr": 50000})

    def test_5_paper_bot_evaluates_signal(self):
        self.login()
        self.assertEqual(self.post("/api/bot", {"on": True}).status_code, 200)
        r = self.post("/api/evaluate")
        self.assertEqual(r.status_code, 200, r.text)
        sig = r.json()["signal"]
        self.assertIn(sig["signal"], ("LONG", "SHORT", "NONE"))
        self.assertGreater(sig["stop_dist"], 0)
        st = self.s.get(self.base + "/api/status", timeout=30).json()
        self.assertIsNotNone(st["preview"])
        self.assertGreaterEqual(st["preview"]["lots"], 1)
        self.post("/api/bot", {"on": False})
        (self.tmp / "status.json").write_text(json.dumps(st), encoding="utf-8")   # for the screenshot step
        print(f"\n  live Delta signal: {sig['signal']} | close {sig['close']:,.1f} | EMA200 {sig['ema']:,.1f} | ADX {sig['adx']:.1f} "
              f"| 2xATR {sig['stop_dist']:,.0f} pts | next-trade lots {st['preview']['lots']}")
        shot = screenshot(st)
        if shot:
            print(f"  dashboard screenshot: {shot}")


def screenshot(status):
    """Render index.html with the real status JSON (fetch stubbed) in headless Edge -> data/dashboard.png."""
    edge = next((p for p in [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                             r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"] if Path(p).exists()), None)
    if not edge:
        return None
    html = (ROOT / "web" / "static" / "index.html").read_text(encoding="utf-8")
    keys = {"testnet": {"saved": True, "key": "Fake…uvw"}, "live": {"saved": False, "key": ""}, "live_allowed": False}
    stub = ("<script>const __S=" + json.dumps(status) + ";const __K=" + json.dumps(keys) +
            ";window.fetch=async(p)=>({ok:true,status:200,json:async()=>p.includes('/api/keys')?__K:__S});</script>")
    tmp = Path(tempfile.mkdtemp()) / "dash.html"
    tmp.write_text(html.replace("<script>", stub + "<script>", 1), encoding="utf-8")
    out = ROOT / "data" / "dashboard.png"
    out.parent.mkdir(exist_ok=True)
    subprocess.run([edge, "--headless=new", "--disable-gpu", "--virtual-time-budget=4000", "--window-size=1400,1900",
                    f"--screenshot={out}", tmp.as_uri()], capture_output=True, timeout=90)
    return out if out.exists() else None


if __name__ == "__main__":
    unittest.main()
